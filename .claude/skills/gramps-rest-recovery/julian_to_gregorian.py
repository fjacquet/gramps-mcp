# gramps-mcp - AI-Powered Genealogy Research & Management
# Copyright (C) 2026 cabout.me
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Switch events from the Julian to the Gregorian calendar.

The MCP tools cannot do it: DateValue forbids `calendar` and merge.py keeps
the stored one. So: full GET, flip calendar + sortval, full PUT of the whole
record, then re-read and diff. Dry run unless --go.

Usage, from the repo root:
    uv run python .claude/skills/gramps-rest-recovery/julian_to_gregorian.py \
        E2670 E2672 [--go]
"""

import asyncio
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from src.gramps_mcp.client import GrampsWebAPIClient  # noqa: E402
from src.gramps_mcp.goql import build_rules  # noqa: E402
from src.gramps_mcp.models.api_calls import ApiCalls  # noqa: E402

# Reason: Gramps sortval is the Julian Day Number of the Gregorian date.
JDN_OFFSET = 1721425
DROP = ("change", "profile", "extended")


async def fix(cl: GrampsWebAPIClient, gid: str, go: bool) -> None:
    """Flip one event to Gregorian; print before/after and any collateral diff."""
    rows = await cl.make_api_call(
        ApiCalls.GET_EVENTS, params={"rules": build_rules(f'gramps_id == "{gid}"')}
    )
    hits = [r for r in rows if r.get("gramps_id") == gid]
    assert len(hits) == 1, (gid, len(hits))
    url = cl.base_url.rstrip("/") + f"/events/{hits[0]['handle']}"
    headers = await cl._get_headers()
    full = (await cl.auth_manager.client.get(url, headers=headers)).json()
    d = full["date"]
    if d.get("calendar") != 1:
        print(gid, "skip: calendar is", d.get("calendar"))
        return
    # shortcut: simple dates only (no range/span, exact day), handle those by hand.
    if len(d["dateval"]) != 4 or 0 in d["dateval"][:3]:
        print(gid, "skip: not a simple exact date", d["dateval"])
        return
    day, month, year = d["dateval"][:3]
    sortval = datetime.date(year, month, day).toordinal() + JDN_OFFSET
    print(gid, "before", d["calendar"], d["dateval"], d["sortval"], "->", sortval)
    if not go:
        return
    d["calendar"], d["sortval"] = 0, sortval
    for k in DROP:
        full.pop(k, None)
    put = await cl.auth_manager.client.put(url, headers=headers, json=full)
    print(gid, "PUT", put.status_code)
    after = (await cl.auth_manager.client.get(url, headers=headers)).json()
    diff = [
        k
        for k in set(full) | set(after)
        if k not in ("date", *DROP) and full.get(k) != after.get(k)
    ]
    a = after["date"]
    print(gid, "after", json.dumps([a["calendar"], a["dateval"], a["sortval"]]))
    assert a["calendar"] == 0 and a["sortval"] == sortval and not diff, diff


async def main() -> None:
    """Run over the gramps_ids given on the command line."""
    cl = GrampsWebAPIClient()
    for gid in (a for a in sys.argv[1:] if a != "--go"):
        await fix(cl, gid, "--go" in sys.argv)


asyncio.run(main())
