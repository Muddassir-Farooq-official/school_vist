"""The result-approval screens exist and are wired to the workflow."""
from __future__ import annotations

import pytest

from app.main import ADMIN_NAV_ITEMS

pytestmark = pytest.mark.asyncio


async def test_the_admin_has_a_result_approval_page_with_four_lists(app_client):
    entry = next(i for i in ADMIN_NAV_ITEMS if i["slug"] == "result-sheets")
    assert entry["href"] == "/dashboard/admin/result-sheets" and entry["group"] == "Teaching & exams"
    html = (await app_client.get(entry["href"])).text
    for tab in ("SUBMITTED", "APPROVED", "PUBLISHED", "RETURNED"):
        assert f'data-tab="{tab}"' in html, tab
    for needle in ('id="rs-publish-all"', 'id="rs-modal"', 'id="rs-act"', 'id="rs-projection"', "result-sheets-admin.js"):
        assert needle in html, needle
    js = (await app_client.get("/static/js/result-sheets-admin.js")).text
    for needle in ("/publish-approved", 'act("approve"', "/return", "correction_reason", "Correct a published mark", "Publish to students"):
        assert needle in js, needle


async def test_the_admin_can_edit_the_grading_scale_and_open_result_cards(app_client):
    html = (await app_client.get("/dashboard/admin/result-sheets")).text
    for needle in ('data-tab="SCALE"', 'data-tab="CARDS"', 'id="gs-body"', 'id="gs-save"', 'id="gs-reset"', 'id="rc-q"', 'id="rc-modal"', 'id="rc-pdf"', "Changing the scale does not change results that are already published", "Start again from the standard scale"):
        assert needle in html, needle
    js = (await app_client.get("/static/js/result-sheets-admin.js")).text
    for needle in ("/scale", "/transcript", "transcript.pdf", "rs-dist", "<th>Grade</th>"):
        assert needle in js, needle
