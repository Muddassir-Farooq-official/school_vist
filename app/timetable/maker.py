"""The automatic timetable maker (11.5), as vist_lms's "Make & publish": it places every section's lessons in the week.

Rules it always keeps (hard):
- a section has one lesson in a period; no lessons in breaks or on days the school is closed
- a teacher is in one place at a time, never in a period marked busy, and has at most `teacher_max_per_day` lessons a day
- each subject gets exactly its periods a week; a double period is two periods next to each other with no break between
- a subject has at most `same_subject_per_day` periods in a section's day (raised for a subject with more periods a week
  than the week can spread; a double counts as two)
Wishes (soft, in this order): a subject spread over the week; a teacher's lessons spread over their days.

It is a greedy maker with a small repair step, run many times with a different order each time; the best try (fewest
periods left out) wins. Whatever it cannot place is reported with the reason, so the office can change a rule and make it again.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from typing import Any, Hashable, Sequence

Key = Hashable


@dataclass
class Lesson:
    section: Key
    subject: Key
    teacher: Key | None
    per_week: int
    doubles: int = 0


@dataclass
class Unit:
    lesson: int            # index into lessons
    size: int              # 1, or 2 for a double


@dataclass
class Result:
    slots: list[tuple[Key, int, Key, Key, Key | None]] = field(default_factory=list)   # (section, day, period, subject, teacher)
    unplaced: list[dict] = field(default_factory=list)                                 # {lesson, missing, why}
    tries: int = 0

    @property
    def missing(self) -> int:
        return sum(u["missing"] for u in self.unplaced)


def make(days: list[int], periods: Sequence[tuple[Any, bool]], lessons: list[Lesson], *, busy: Any = None,
         teacher_max_per_day: int = 0, same_subject_per_day: int = 1, seconds: float = 4.0, tries: int = 400, seed: int = 1) -> Result:
    """`periods` in the order of the day as (id, is_break); `busy` = (teacher, day, period) they cannot teach (marked busy, or
    teaching a section this run leaves as it is)."""
    busy = busy or set()
    teach = [p for p, brk in periods if not brk]
    # a double needs two teaching periods side by side with no break between
    pairs = [(periods[i][0], periods[i + 1][0]) for i in range(len(periods) - 1) if not periods[i][1] and not periods[i + 1][1]]
    rng = random.Random(seed)
    best: Result | None = None
    start = time.monotonic()
    n = 0
    while n < tries and (n == 0 or time.monotonic() - start < seconds):
        r = _one_try(days, teach, pairs, lessons, busy, teacher_max_per_day, same_subject_per_day, rng)
        n += 1
        if best is None or r.missing < best.missing:
            best = r
        if best.missing == 0:
            break
    assert best is not None
    best.tries = n
    return best


def _cap(lesson: Lesson, ndays: int, same: int) -> int:
    need = -(-lesson.per_week // max(ndays, 1))           # e.g. 8 periods in 6 days: up to 2 a day
    return max(same, need, 2 if lesson.doubles else 1)


def _one_try(days, teach, pairs, lessons, busy, tmax, same, rng) -> Result:
    sec_at: dict = {}                    # (section, day, period) -> unit index
    t_at: dict = {}                      # (teacher, day, period) -> unit index (this run's lessons)
    t_day: dict = {}                     # (teacher, day) -> lessons that day
    s_day: dict = {}                     # (lesson, day) -> periods of that subject that day
    placed: dict[int, list[tuple[int, tuple]]] = {}      # unit -> [(day, (period, ...))]
    caps = [_cap(le, len(days), same) for le in lessons]

    units = [Unit(i, 2) for i, le in enumerate(lessons) for _ in range(le.doubles)] + \
            [Unit(i, 1) for i, le in enumerate(lessons) for _ in range(max(le.per_week - 2 * le.doubles, 0))]
    # the hardest first: doubles, then the teachers with the most lessons and busy periods; ties in a new order each try
    load: dict = {}
    for le in lessons:
        if le.teacher is not None:
            load[le.teacher] = load.get(le.teacher, 0) + le.per_week
    nbusy: dict = {}
    for t, _, _ in busy:
        nbusy[t] = nbusy.get(t, 0) + 1
    keyed = [(-u.size, -(load.get(lessons[u.lesson].teacher, 0) + nbusy.get(lessons[u.lesson].teacher, 0)), rng.random(), k) for k, u in enumerate(units)]
    order = [k for *_, k in sorted(keyed)]

    def fits(k: int, day: int, ps: tuple) -> bool:
        le = lessons[units[k].lesson]
        if any((le.section, day, p) in sec_at for p in ps):
            return False
        if s_day.get((units[k].lesson, day), 0) + len(ps) > caps[units[k].lesson]:
            return False
        if le.teacher is not None:
            if any((le.teacher, day, p) in busy or (le.teacher, day, p) in t_at for p in ps):
                return False
            if tmax and t_day.get((le.teacher, day), 0) + len(ps) > tmax:
                return False
        return True

    def put(k: int, day: int, ps: tuple) -> None:
        li = units[k].lesson
        le = lessons[li]
        for p in ps:
            sec_at[(le.section, day, p)] = k
            if le.teacher is not None:
                t_at[(le.teacher, day, p)] = k
        if le.teacher is not None:
            t_day[(le.teacher, day)] = t_day.get((le.teacher, day), 0) + len(ps)
        s_day[(li, day)] = s_day.get((li, day), 0) + len(ps)
        placed.setdefault(k, []).append((day, ps))

    def take(k: int) -> tuple[int, tuple]:
        li = units[k].lesson
        le = lessons[li]
        day, ps = placed[k].pop()
        if not placed[k]:
            del placed[k]
        for p in ps:
            sec_at.pop((le.section, day, p), None)
            if le.teacher is not None:
                t_at.pop((le.teacher, day, p), None)
        if le.teacher is not None:
            t_day[(le.teacher, day)] -= len(ps)
        s_day[(li, day)] -= len(ps)
        return day, ps

    def options(k: int) -> list[tuple[int, tuple]]:
        shapes = pairs if units[k].size == 2 else [(p,) for p in teach]
        return [(d, ps) for d in days for ps in shapes if fits(k, d, ps)]

    def score(k: int, day: int, ps: tuple) -> float:
        le = lessons[units[k].lesson]
        s = 4.0 * s_day.get((units[k].lesson, day), 0)                       # the same subject again that day
        if le.teacher is not None:
            s += 0.5 * t_day.get((le.teacher, day), 0)                         # a heavy day for the teacher
        return s + rng.random() * 0.3

    left: list[int] = []
    for k in order:
        opts = options(k)
        if opts:
            d, ps = min(opts, key=lambda o: score(k, o[0], o[1]))
            put(k, d, ps)
        elif not _repair(k, units, lessons, days, teach, pairs, sec_at, t_at, fits, put, take, options, rng):
            left.append(k)

    out = Result()
    for k, places in placed.items():
        le = lessons[units[k].lesson]
        for d, ps in places:
            for p in ps:
                out.slots.append((le.section, d, p, le.subject, le.teacher))
    missing: dict[int, int] = {}
    for k in left:
        missing[units[k].lesson] = missing.get(units[k].lesson, 0) + units[k].size
    for li, m in missing.items():
        out.unplaced.append({"lesson": li, "missing": m, "why": _why(lessons[li], li, lessons, days, teach, busy, tmax)})
    return out


def _repair(k, units, lessons, days, teach, pairs, sec_at, t_at, fits, put, take, options, rng) -> bool:
    """No room for unit k: free a place by moving one lesson of the same teacher (or section) somewhere else."""
    le = lessons[units[k].lesson]
    shapes = pairs if units[k].size == 2 else [(p,) for p in teach]
    tried = 0
    cand = [(d, ps) for d in days for ps in shapes]
    rng.shuffle(cand)
    for d, ps in cand:
        if tried > 40:
            break
        # who blocks this place: the teacher's other lesson there (only this run's), or the section's own lesson there
        blockers = set()
        for p in ps:
            if le.teacher is not None and (le.teacher, d, p) in t_at:
                blockers.add(t_at[(le.teacher, d, p)])
            if (le.section, d, p) in sec_at:
                blockers.add(sec_at[(le.section, d, p)])
        if len(blockers) != 1:
            continue
        b = blockers.pop()
        if units[b].size != 1 or b == k:
            continue
        tried += 1
        old = take(b)
        if fits(k, d, ps):
            put(k, d, ps)
            alt = [o for o in options(b) if o != old]
            if alt:
                put(b, *alt[0])
                return True
            take(k)
        put(b, *old)
    return False


def _why(le: Lesson, li: int, lessons: list[Lesson], days: list[int], teach: list, busy: set, tmax: int) -> str:
    week = len(days) * len(teach)
    sec_total = sum(x.per_week for x in lessons if x.section == le.section)
    if sec_total > week:
        return f"The section has {sec_total} periods a week to place but only {week} in the week."
    if le.teacher is not None:
        t_total = sum(x.per_week for x in lessons if x.teacher == le.teacher)
        free = week - sum(1 for t, _, _ in busy if t == le.teacher)
        if t_total > free:
            return f"The teacher has {t_total} lessons a week but only {free} periods free."
        if tmax and t_total > tmax * len(days):
            return f"The teacher has {t_total} lessons a week, more than {tmax} a day allows."
    if le.doubles:
        return "No two free periods side by side for the double period on enough days."
    return "The teacher's free periods do not meet the section's free periods often enough. Mark fewer busy periods, allow more lessons a day, or let the subject come twice a day."
