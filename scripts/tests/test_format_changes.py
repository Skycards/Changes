import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import format_changes as fc  # noqa: E402


class HelpersTest(unittest.TestCase):
    def test_na(self):
        self.assertEqual(fc.na(None), "N/A")
        self.assertEqual(fc.na(0), "N/A")
        self.assertEqual(fc.na(""), "N/A")
        self.assertEqual(fc.na(9), "9")
        self.assertEqual(fc.na(16.3, "m"), "16.3m")

    def test_diff_added_removed_updated(self):
        old = [{"id": "A", "v": 1}, {"id": "B", "v": 2}]
        new = [{"id": "B", "v": 9}, {"id": "C", "v": 3}]
        fields = [("V", lambda r: str(r["v"]))]
        added, updated, removed = fc.diff(old, new, "id", fields)
        self.assertEqual([r["id"] for r in added], ["C"])
        self.assertEqual([r["id"] for r in removed], ["A"])
        self.assertEqual([(o["id"], n["id"]) for o, n in updated], [("B", "B")])

    def test_diff_no_change_not_updated(self):
        old = [{"id": "A", "v": 1}]
        new = [{"id": "A", "v": 1}]
        fields = [("V", lambda r: str(r["v"]))]
        added, updated, removed = fc.diff(old, new, "id", fields)
        self.assertEqual((added, updated, removed), ([], [], []))


class ModelsTest(unittest.TestCase):
    def _row(self, **kw):
        base = {"id": "PC12", "manufacturer": "PILATUS", "name": "PC-12 Eagle",
                "rareness": 322, "xp": 2610, "firstFlight": 1991, "wingspan": 16.3,
                "maxSpeed": 285, "seats": 9, "mtow": 4740}
        base.update(kw)
        return base

    def test_added_full_stat_sheet(self):
        msg, tldr = fc.format_models([], [self._row()], "L")
        self.assertIn("## \U0001F6A8 Airpedia aircraft update", msg)
        self.assertIn("### Added (1)", msg)
        self.assertIn("`PC12` PILATUS PC-12 Eagle", msg)
        self.assertIn("- Rarity: 3.22 (2610 xp)", msg)
        self.assertIn("- Weight: 4.74T", msg)
        self.assertIn("- Speed: 285kts", msg)
        self.assertIn("- Wingspan: 16.3m", msg)
        self.assertIn("For all changes see [commit](<L>)", msg)
        self.assertIn("- Added (1): `PC12`", msg)
        self.assertIn("- Removed (0): none", msg)

    def test_updated_only_changed_stats(self):
        old = self._row(seats=None, wingspan=9.9)
        new = self._row(seats=2, wingspan=9.91)
        msg, tldr = fc.format_models([old], [new], "L")
        self.assertIn("### Updated (1)", msg)
        self.assertIn("- Wingspan: 9.9m " + fc.ARROW + " 9.91m", msg)
        self.assertIn("- Seats: N/A " + fc.ARROW + " 2", msg)
        self.assertNotIn("- Speed:", msg.split("### Updated")[1])

    def test_na_weight_and_rarity(self):
        msg, _ = fc.format_models([], [self._row(mtow=None, rareness=None)], "L")
        self.assertIn("- Weight: N/A", msg)
        self.assertIn("- Rarity: N/A", msg)

    def test_attachment_summary_uses_id_and_aircraft_total(self):
        tldr = "Aircraft update: 1 added · 0 updated · 0 removed"
        summary = fc.attachment_summary("models", [], [self._row()], tldr)
        self.assertEqual(
            summary,
            "Aircraft update: 1 added · 0 updated · 0 removed\n\n"
            "- Added (1): `PC12`\n- Removed (0): none\n\n"
            "Total aircraft: 1",
        )

    def test_attachment_summary_caps_long_code_list(self):
        # A huge Added list is truncated with a "+N more" note so the summary
        # stays under Discord's content limit.
        rows = [self._row(id=f"M{n:04d}") for n in range(500)]
        tldr = "Aircraft update: 500 added · 0 updated · 0 removed"
        summary = fc.attachment_summary("models", [], rows, tldr)
        self.assertIn("- Added (500): `M0000,", summary)
        self.assertIn("more", summary)
        self.assertLess(len(summary), 1900)

    def test_tldr_counts(self):
        _, tldr = fc.format_models([], [self._row()], "L")
        self.assertEqual(tldr, "Aircraft update: 1 added · 0 updated · 0 removed")

    def test_total_footer(self):
        msg, _ = fc.format_models([], [self._row()], "L")
        self.assertIn("Total aircraft: 1", msg)
        self.assertLess(msg.index("Total aircraft: 1"), msg.index("For all changes see [commit](<L>)"))

    def test_misc_only_non_gameplay_change(self):
        old = self._row(logoId="a")
        new = self._row(logoId="b")
        msg, tldr = fc.format_models([old], [new], "L")
        self.assertIn("Some miscellaneous changes were made to aircraft", msg)
        self.assertIn("View them here: [commit](<L>)", msg)
        self.assertEqual(tldr, "Miscellaneous aircraft changes (non-gameplay)")
        self.assertNotIn("### Added", msg)


class AirportsTest(unittest.TestCase):
    def _ap(self, **kw):
        base = {"id": 1, "iata": "AMS", "icao": "EHAM",
                "name": "Amsterdam Schiphol Airport", "city": "Amsterdam",
                "placeCode": "NL"}
        base.update(kw)
        return base

    def test_added_grouped_with_link(self):
        new = [self._ap()]
        msg, tldr = fc.format_airports([], new, "L")
        self.assertIn("## \U0001F6A8 Airpedia airports update", msg)
        self.assertIn("**EUROPE**", msg)
        self.assertIn("\U0001F1F3\U0001F1F1 Netherlands", msg)
        self.assertIn(
            "  + [Amsterdam Schiphol Airport]"
            "(<https://www.flightradar24.com/data/airports/AMS>) (`AMS`/`EHAM`)",
            msg,
        )
        self.assertIn("- Added (1): `AMS`", msg)

    def test_region_subgrouping_and_no_iata(self):
        jfk = self._ap(id=2, iata="JFK", icao="KJFK",
                       name="John F Kennedy", city="Queens", placeCode="US-NY")
        noiata = self._ap(id=3, iata=None, icao="KXYZ", name="Tiny", placeCode="US-NE")
        msg, _ = fc.format_airports([], [jfk, noiata], "L")
        self.assertIn("**NORTH AMERICA**", msg)
        self.assertIn("  New York", msg)
        self.assertIn(
            "    + [John F Kennedy]"
            "(<https://www.flightradar24.com/data/airports/JFK>) (`JFK`/`KJFK`)",
            msg,
        )
        # Airports without an IATA are not real airports -> dropped entirely.
        self.assertNotIn("Tiny", msg)
        self.assertIn("- Added (1): `JFK`", msg)

    def test_updated_shows_field_changes(self):
        old = self._ap(id=2, iata="JFK", icao="KJFK", name="John F Kennedy",
                       city="Queens", placeCode="US-NY")
        new = self._ap(id=2, iata="JFK", icao="KJFK", name="John F Kennedy",
                       city="New York", placeCode="US-NJ")
        msg, _ = fc.format_airports([old], [new], "L")
        self.assertIn("### Updated (1)", msg)
        self.assertIn("    ~ [John F Kennedy]"
                      "(<https://www.flightradar24.com/data/airports/JFK>) (`JFK`/`KJFK`)", msg)
        self.assertIn("      \\- City: Queens " + fc.ARROW + " New York", msg)
        self.assertIn("      \\- Region: New York " + fc.ARROW + " New Jersey", msg)

    def test_updated_pin_move_and_elevation(self):
        old = self._ap(lat=-25.037216, lon=33.627483, alt=26)
        new = self._ap(lat=-24.895617, lon=33.752995, alt=399)
        msg, _ = fc.format_airports([old], [new], "L")
        self.assertIn("### Updated (1)", msg)
        self.assertIn("\\- Position moved 20.2 km ↗ northeast: -25.037216, 33.627483 "
                      + fc.ARROW + " [-24.895617, 33.752995](<https://www.google.com/maps?q=-24.895617,33.752995>)", msg)
        self.assertIn("\\- Elevation: 26 ft " + fc.ARROW + " 399 ft (+373 ft)", msg)

    def test_float_noise_in_position_is_not_an_update(self):
        old = self._ap(lat=52.308601, lon=4.76389, alt=-11)
        new = self._ap(lat=52.30860100001, lon=4.76389, alt=-11)
        msg, _ = fc.format_airports([old], [new], "L")
        self.assertNotIn("Updated", msg)

    def test_tiny_pin_move_and_small_alt_not_an_update(self):
        old = self._ap(lat=52.308601, lon=4.76389, alt=-11)
        new = self._ap(lat=52.308650, lon=4.76389, alt=-10)
        msg, tldr = fc.format_airports([old], [new], "L")
        self.assertNotIn("Updated (1)", msg)
        self.assertEqual(tldr, "Miscellaneous airports changes (non-gameplay)")

    def test_tiny_pin_move_hidden_next_to_real_change(self):
        old = self._ap(lat=52.308601, lon=4.76389, city="Amsterdam")
        new = self._ap(lat=52.308650, lon=4.76389, city="Haarlemmermeer")
        msg, _ = fc.format_airports([old], [new], "L")
        self.assertIn("City: Amsterdam", msg)
        self.assertNotIn("Position", msg)

    def test_updated_name_marks_word_changes(self):
        old = self._ap(name="Schiphol Airport")
        new = self._ap(name="Amsterdam Schiphol Airport")
        msg, _ = fc.format_airports([old], [new], "L")
        self.assertIn('\\- Name: "Schiphol Airport" → "**Amsterdam** Schiphol Airport"', msg)

    def test_losing_iata_counts_as_removed(self):
        # Upstream never deletes airports; it nulls iata/icao but keeps the id
        # row. Such an airport is effectively removed, not a silent update.
        old = self._ap(id=9, iata="ZAJ", icao="OAZJ", name="Zaranj Airport",
                       placeCode="AF")
        new = self._ap(id=9, iata=None, icao=None, name="Zaranj Airport",
                       placeCode="AF")
        msg, tldr = fc.format_airports([old], [new], "L")
        self.assertIn("### Removed (1)", msg)
        self.assertIn(
            "Zaranj Airport]"
            "(<https://www.flightradar24.com/data/airports/ZAJ>) (`ZAJ`/`OAZJ`)",
            msg,
        )
        self.assertIn("- Removed (1): `ZAJ`", msg)
        self.assertEqual(tldr, "Airports update: 0 added · 0 updated · 1 removed")

    def test_became_major_listed_below_total(self):
        old = self._ap(id=2, iata="AAR", size=100)
        new = self._ap(id=2, iata="AAR", size=fc.AIRPORT_MAJOR_SIZE + 1)
        msg, _ = fc.format_airports([old], [new], "L")
        self.assertIn("### Unlockable airports changes", msg)
        self.assertIn("Became major: `AAR`", msg)
        self.assertNotIn("Became minor:", msg)
        # The section sits below the TOTAL block.
        self.assertLess(msg.index("### TOTAL"),
                        msg.index("### Unlockable airports changes"))

    def test_became_minor_listed(self):
        old = self._ap(id=2, iata="ASW", size=fc.AIRPORT_MAJOR_SIZE + 1)
        new = self._ap(id=2, iata="ASW", size=100)
        msg, _ = fc.format_airports([old], [new], "L")
        self.assertIn("Became minor: `ASW`", msg)
        self.assertNotIn("Became major:", msg)

    def test_threshold_is_major_inclusive(self):
        # size == threshold counts as major.
        old = self._ap(id=2, iata="AAR", size=fc.AIRPORT_MAJOR_SIZE - 1)
        new = self._ap(id=2, iata="AAR", size=fc.AIRPORT_MAJOR_SIZE)
        msg, _ = fc.format_airports([old], [new], "L")
        self.assertIn("Became major: `AAR`", msg)

    def test_size_transition_alone_is_not_misc(self):
        # A category change with no other tracked field change still produces a
        # real message, not the "miscellaneous" notice.
        old = self._ap(id=2, iata="AAR", size=100)
        new = self._ap(id=2, iata="AAR", size=fc.AIRPORT_MAJOR_SIZE + 1)
        msg, tldr = fc.format_airports([old], [new], "L")
        self.assertNotIn("miscellaneous", msg)
        self.assertIn("Became major: `AAR`", msg)

    def test_no_section_when_no_transition(self):
        old = self._ap(id=2, iata="AAR", size=100, name="Old")
        new = self._ap(id=2, iata="AAR", size=200, name="New")
        msg, _ = fc.format_airports([old], [new], "L")
        self.assertNotIn("Unlockable airports changes", msg)

    def test_refilled_iata_counts_as_added(self):
        # An airport that regains an IATA (was null) is treated as newly added.
        old = self._ap(id=2, iata=None, icao="KXYZ", name="Reborn", placeCode="US-NY")
        new = self._ap(id=2, iata="RBN", icao="KXYZ", name="Reborn", placeCode="US-NY")
        msg, tldr = fc.format_airports([old], [new], "L")
        self.assertIn("### Added (1)", msg)
        self.assertIn("- Added (1): `RBN`", msg)
        self.assertEqual(tldr, "Airports update: 1 added · 0 updated · 0 removed")

    def test_total_footer(self):
        msg, _ = fc.format_airports([], [self._ap()], "L")
        self.assertIn("Total airports: 1", msg)

    def test_misc_only_non_gameplay_change(self):
        old = self._ap(distance=10)
        new = self._ap(distance=20)
        msg, tldr = fc.format_airports([old], [new], "L")
        self.assertIn("Some miscellaneous changes were made to airports", msg)
        self.assertEqual(tldr, "Miscellaneous airports changes (non-gameplay)")
        self.assertNotIn("### Added", msg)

    def test_attachment_summary_added_removed_and_total(self):
        # The file-attachment summary shows the tldr, Added/Removed IATA lists
        # (Updated omitted), and the total. The commit body keeps the terse tldr.
        old = self._ap(id=1, iata="AMS", icao="EHAM")
        jfk = self._ap(id=2, iata="JFK", icao="KJFK", name="JFK", placeCode="US-NY")
        tldr = "Airports update: 1 added · 0 updated · 0 removed"
        summary = fc.attachment_summary("airports", [old], [old, jfk], tldr)
        self.assertEqual(
            summary,
            "Airports update: 1 added · 0 updated · 0 removed\n\n"
            "- Added (1): `JFK`\n- Removed (0): none\n\n"
            "Total airports: 2",
        )


class FleetsTest(unittest.TestCase):
    def _al(self, **kw):
        base = {"id": 1, "iata": "LH", "icao": "DLH", "name": "Lufthansa",
                "placeCode": "DE", "fleet": list(range(320))}
        base.update(kw)
        return base

    def test_added_link_and_aircraft(self):
        msg, tldr = fc.format_fleets([], [self._al()], "L")
        self.assertIn("## \U0001F6A8 Airpedia fleets update", msg)
        self.assertIn("\U0001F1E9\U0001F1EA Germany", msg)
        self.assertIn(
            "  + [Lufthansa]"
            "(<https://www.flightradar24.com/data/airlines/lh-dlh/fleet>) (`LH`/`DLH`)",
            msg,
        )
        self.assertIn("    \\- Aircraft: 320", msg)
        self.assertIn("- Added (1): `DLH`", msg)

    def test_null_iata_uses_icao_link(self):
        al = self._al(id=2, iata=None, icao="NAX", name="Norwegian", placeCode="NO",
                      fleet=[1, 2])
        msg, _ = fc.format_fleets([], [al], "L")
        self.assertIn(
            "  + [Norwegian]"
            "(<https://www.flightradar24.com/data/airlines/nax/fleet>) (`NAX`)",
            msg,
        )

    def test_updated_fleet_count(self):
        old = self._al(fleet=list(range(250)))
        new = self._al(fleet=list(range(255)))
        msg, _ = fc.format_fleets([old], [new], "L")
        self.assertIn("### Updated (1)", msg)
        self.assertIn("    \\- Aircraft: 250 " + fc.ARROW + " 255", msg)

    def test_emptied_fleet_counts_as_removed(self):
        # A fleet dropping to 0 aircraft is effectively gone, not an update.
        old = self._al(fleet=list(range(3)))
        new = self._al(fleet=[])
        msg, tldr = fc.format_fleets([old], [new], "L")
        self.assertIn("### Removed (1)", msg)
        self.assertIn("- Removed (1): `DLH`", msg)
        self.assertNotIn("### Updated (1)", msg)
        self.assertEqual(tldr, "Fleets update: 0 added · 0 updated · 1 removed")

    def test_refilled_fleet_counts_as_added(self):
        # A fleet climbing back to >=1 aircraft is treated as newly added.
        old = self._al(fleet=[])
        new = self._al(fleet=list(range(2)))
        msg, tldr = fc.format_fleets([old], [new], "L")
        self.assertIn("### Added (1)", msg)
        self.assertIn("- Added (1): `DLH`", msg)
        self.assertEqual(tldr, "Fleets update: 1 added · 0 updated · 0 removed")

    def test_always_empty_fleet_ignored(self):
        old = self._al(fleet=[])
        new = self._al(fleet=[], name="Renamed")
        msg, tldr = fc.format_fleets([old], [new], "L")
        self.assertIn("Some miscellaneous changes were made to fleets", msg)

    def test_total_footer(self):
        msg, _ = fc.format_fleets([], [self._al()], "L")
        self.assertIn("Total fleets: 1", msg)

    def test_attachment_summary_uses_icao_and_fleet_total(self):
        tldr = "Fleets update: 1 added · 0 updated · 0 removed"
        summary = fc.attachment_summary("airlines", [], [self._al()], tldr)
        self.assertEqual(
            summary,
            "Fleets update: 1 added · 0 updated · 0 removed\n\n"
            "- Added (1): `DLH`\n- Removed (0): none\n\n"
            "Total fleets: 1",
        )

    def test_misc_only_non_gameplay_change(self):
        old = self._al(logoId="a")
        new = self._al(logoId="b")
        msg, tldr = fc.format_fleets([old], [new], "L")
        self.assertIn("Some miscellaneous changes were made to fleets", msg)
        self.assertEqual(tldr, "Miscellaneous fleets changes (non-gameplay)")
        self.assertNotIn("### Added", msg)


class ComparisonTest(unittest.TestCase):
    def _country(self, name, iso, added=None, removed=None, changed=None,
                 fr24=0, sky=0):
        country = {"country_name": name, "iso_code": iso,
                   "fr24_count": fr24, "skycards_count": sky,
                   "added_airports": added or [], "removed_airports": removed or []}
        # Old (git-historical) diff files predate changed_airports; only carry
        # the key when a test supplies it so both shapes stay covered.
        if changed is not None:
            country["changed_airports"] = changed
        return {iso: country}

    def _ap(self, name, iata, icao):
        return {"name": name, "iata": iata, "icao": icao,
                "link": f"https://www.flightradar24.com/data/airports/{(iata or icao).lower()}"}

    def _chg(self, name, iata, icao, changes, place_code=None):
        r = {"name": name, "iata": iata, "icao": icao, "changes": changes}
        if place_code:
            r["placeCode"] = place_code
        return r

    def test_lid_appended_to_codes(self):
        ap = self._ap("Teterboro", "TEB", "KTEB")
        ap["lid"] = "TEB"
        new = {"countries": self._country("United States", "US", fr24=1, added=[ap])}
        msg, _ = fc.format_comparison({"countries": {}}, new, set(), set(), "L")
        self.assertIn("(`TEB`/`KTEB`/`TEB`)", msg)

    def test_lid_appended_on_changed_line(self):
        ap = self._chg("Teterboro", "TEB", "KTEB",
                       {"name": {"old": "A", "new": "B"}}, "US-NJ")
        ap["lid"] = "TEB"
        new = {"countries": self._country("United States", "US", fr24=1, changed=[ap])}
        msg, _ = fc.format_comparison({"countries": {}}, new, set(), set(), "L")
        self.assertIn("(`TEB`/`KTEB`/`TEB`)\n      \\- Name", msg)

    def test_new_to_be_added_listed(self):
        old = {"countries": {}}
        new = {"countries": self._country("Netherlands", "NL", fr24=1,
                                          added=[self._ap("Schiphol", "AMS", "EHAM")])}
        msg, tldr = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("## \U0001F6A8 Airpedia airport comparison update", msg)
        self.assertIn("**To be added** (new)", msg)
        self.assertIn("  + [Schiphol]", msg)
        self.assertIn("**OVERALL**", msg)
        self.assertIn("To be added: 1 · To be updated: 0 · "
                      "To be removed: 0 · 1 countries", msg)
        self.assertNotIn("**To be updated**", msg)
        self.assertIn("1 to add", tldr)

    def _ap_pc(self, name, iata, icao, place_code):
        r = self._ap(name, iata, icao)
        r["placeCode"] = place_code
        return r

    def test_subdivisioned_country_nests_by_state(self):
        old = {"countries": {}}
        new = {"countries": {"US": {
            "country_name": "United States", "iso_code": "US",
            "fr24_count": 3, "skycards_count": 1,
            "added_airports": [
                self._ap_pc("Los Angeles", "LAX", "KLAX", "US-CA"),
                self._ap_pc("Dallas", "DFW", "KDFW", "US-TX"),
            ],
            "removed_airports": [],
        }}}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        # State names appear as sub-headings, airports indented one level deeper.
        self.assertIn("California", msg)
        self.assertIn("Texas", msg)
        self.assertIn("    + [Los Angeles]", msg)
        self.assertIn("    + [Dallas]", msg)

    def test_flat_country_not_nested_by_region(self):
        old = {"countries": {}}
        new = {"countries": self._country("Netherlands", "NL", fr24=1,
                                          added=[self._ap_pc("Schiphol", "AMS", "EHAM", "NL")])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        # No region sub-heading -> airport sits at the two-space country level.
        self.assertIn("  + [Schiphol]", msg)
        self.assertNotIn("    + [Schiphol]", msg)

    def test_new_to_be_removed_listed(self):
        old = {"countries": {}}
        new = {"countries": self._country("Australia", "AU", sky=1,
                                          removed=[self._ap("Old Field", "OLD", "YOLD")])}
        msg, _ = fc.format_comparison(old, new, {"OLD"}, {"OLD"}, "L")
        self.assertIn("**To be removed** (new)", msg)
        self.assertIn("  \\- [Old Field]", msg)

    def test_new_to_be_updated_listed(self):
        old = {"countries": {}}
        new = {"countries": self._country(
            "United States", "US", fr24=1, sky=1,
            changed=[self._chg("McKinney National Airport", "DTX", "KTKI",
                               {"iata": {"old": "QQT", "new": "DTX"}}, "US-TX")])}
        msg, tldr = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("**To be updated** (new)", msg)
        self.assertIn("Texas", msg)
        self.assertIn(
            "    ~ [McKinney National Airport]"
            "(<https://www.flightradar24.com/data/airports/DTX>) "
            "(`DTX`/`KTKI`)\n      \\- IATA: QQT → DTX", msg)
        self.assertIn("1 to update", tldr)

    def test_updated_name_clause(self):
        old = {"countries": {}}
        new = {"countries": self._country(
            "Netherlands", "NL", fr24=1, sky=1,
            changed=[self._chg("New Name", "AMS", "EHAM",
                               {"name": {"old": "Old Name", "new": "New Name"}})])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn('\\- Name: "*Old* Name" → "**New** Name"', msg)

    def test_updated_state_move_groups_under_new_state(self):
        old = {"countries": {}}
        new = {"countries": self._country(
            "United States", "US", fr24=1, sky=1,
            changed=[self._chg("Washington Dulles International Airport",
                               "IAD", "KIAD",
                               {"placeCode": {"old": "US-VA", "new": "US-DC"}},
                               "US-DC")])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("District of Columbia", msg)
        self.assertNotIn("Virginia", msg)
        self.assertIn("\\- State: VA → DC", msg)

    def test_updated_rename_and_move_multi_clause(self):
        old = {"countries": {}}
        new = {"countries": self._country(
            "United States", "US", fr24=1, sky=1,
            # Keys deliberately out of canonical order: the rendered clause
            # order must come from _CHANGE_CLAUSE_ORDER, not dict iteration.
            changed=[self._chg("McKinney National Airport", "DTX", "KTKI",
                               {"placeCode": {"old": "US-VA", "new": "US-TX"},
                                "iata": {"old": "QQT", "new": "DTX"}},
                               "US-TX")])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("\\- IATA: QQT → DTX\n      \\- State: VA → TX", msg)

    def test_updated_unknown_field_renders_generic_clause(self):
        # A future tracked field still gets a clause, after the known four.
        old = {"countries": {}}
        new = {"countries": self._country(
            "Netherlands", "NL", fr24=1, sky=1,
            changed=[self._chg("Rotterdam", "RTM", "EHRD",
                               {"city": {"old": "Old Town", "new": "New Town"},
                                "iata": {"old": "QRT", "new": "RTM"}})])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("\\- IATA: QRT → RTM\n    \\- CITY: Old Town → New Town", msg)

    def test_name_diff_marks_changed_character_blocks(self):
        cases = [
            (("Bujumbura International Airport",
              "Bujumbura Melchior Ndadaye International Airport"),
             ("Bujumbura International Airport",
              "Bujumbura **Melchior Ndadaye** International Airport")),
            (("Pasir Pangaraan Airport", "Pasir Pangarayan Airport"),
             ("Pasir Pangaraan Airport", "Pasir Pangara**y**an Airport")),
            (("Gafsa Ksar International", "Gafsa Ksar International Airport"),
             ("Gafsa Ksar International", "Gafsa Ksar International **Airport**")),
            (("Accra Kotoka Intl Airport", "Accra Kotoka International Airport"),
             ("Accra Kotoka Intl Airport", "Accra Kotoka **International** Airport")),
            (("Old Field Airport", "Airport"),
             ("*Old Field* Airport", "Airport")),
            (("Old Field Airport", "New Town Airport"),
             ("*Old Field* Airport", "**New Town** Airport")),
        ]
        for (old, new), expected in cases:
            self.assertEqual(fc._name_diff(old, new), expected, old)

    def test_name_diff_folds_stray_shared_letters_into_one_block(self):
        # "Mbeya" -> "Songwe" shares an "e"; without folding the old name would
        # read "*Mb*e*ya*".
        old_md, new_md = fc._name_diff("Mbeya Airport", "Songwe Airport")
        self.assertEqual(old_md, "*Mbeya* Airport")
        self.assertEqual(new_md, "**Songwe** Airport")

    def test_name_diff_half_changed_word_marked_whole(self):
        self.assertEqual(
            fc._name_diff("Bombay Chhatrapati Shivaji Airport",
                          "Mumbai Chhatrapati Shivaji Airport"),
            ("*Bombay* Chhatrapati Shivaji Airport",
             "**Mumbai** Chhatrapati Shivaji Airport"))
        self.assertEqual(fc._name_diff("Kiev Zhuliany", "Kyiv Zhuliany"),
                         ("Ki*e*v Zhuliany", "K**y**iv Zhuliany"))

    def test_name_diff_escapes_markdown(self):
        self.assertEqual(fc._name_diff("A_B Field", "A_B Star* Field"),
                         ("A\\_B Field", "A\\_B **Star\\*** Field"))

    def test_name_line_with_missing_side_is_plain(self):
        self.assertEqual(fc._name_line(None, "New"), 'Name: — → "New"')

    def test_compass_directions(self):
        self.assertEqual(fc._compass((0, 0), (1, 0)), "N")
        self.assertEqual(fc._compass((0, 0), (-1, -1)), "SW")
        self.assertEqual(fc._compass((0, 0), (0, 1)), "E")
        self.assertEqual(fc._compass((10, 10), (9.9, 10.1)), "SE")

    def test_updated_position_clause_km_and_new_coords(self):
        old = {"countries": {}}
        new = {"countries": self._country(
            "Mozambique", "MZ", fr24=1, sky=1,
            changed=[self._chg("Xai-Xai Airport", "VJB", "FQXA",
                               {"position": {"old": {"lat": -25.037216, "lon": 33.627483},
                                             "new": {"lat": -24.895617, "lon": 33.752995},
                                             "distance_km": 20.1993}})])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("\\- Position moved 20.2 km ↗ northeast: -25.037216, 33.627483 → "
                      "[-24.895617, 33.752995](<https://www.google.com/maps?q=-24.895617,33.752995>)", msg)

    def test_updated_position_clause_metres_under_1km(self):
        old = {"countries": {}}
        new = {"countries": self._country(
            "Burundi", "BI", fr24=1, sky=1,
            changed=[self._chg("Bujumbura", "BJM", "HBBA",
                               {"position": {"old": {"lat": -3.32401, "lon": 29.31851},
                                             "new": {"lat": -3.322198, "lon": 29.318241},
                                             "distance_km": 0.2037}})])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("\\- Position moved 204 m ↑ north: -3.32401, 29.31851 → "
                      "[-3.322198, 29.318241](<https://www.google.com/maps?q=-3.322198,29.318241>)", msg)

    def test_updated_alt_clause_and_order(self):
        old = {"countries": {}}
        new = {"countries": self._country(
            "Tunisia", "TN", fr24=1, sky=1,
            changed=[self._chg("Gabes", "GAE", "DTTG",
                               {"alt": {"old": 26, "new": 399},
                                "position": {"old": {"lat": 1, "lon": 1},
                                             "new": {"lat": 1.001, "lon": 1},
                                             "distance_km": 0.111},
                                "name": {"old": "A", "new": "Gabes"}})])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn('(`GAE`/`DTTG`)\n'
                      '    \\- Name: "*A*" → "**Gabes**"\n'
                      '    \\- Position moved 111 m ↑ north: 1, 1 → [1.001, 1](<https://www.google.com/maps?q=1.001,1>)\n'
                      '    \\- Elevation: 26 ft → 399 ft (+373 ft)', msg)

    def test_updated_alt_zero_renders_as_number(self):
        old = {"countries": {}}
        new = {"countries": self._country(
            "Netherlands", "NL", fr24=1, sky=1,
            changed=[self._chg("Rotterdam", "RTM", "EHRD",
                               {"alt": {"old": 0, "new": -15}})])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("\\- Elevation: 0 ft → -15 ft", msg)

    def _pos(self, km, new=(1.0, 1.0)):
        return {"old": {"lat": 1.0, "lon": 1.0},
                "new": {"lat": new[0], "lon": new[1]}, "distance_km": km}

    def test_tiny_pin_move_alone_hidden_and_not_counted(self):
        new = {"countries": self._country(
            "Namibia", "NA", fr24=1, sky=1,
            changed=[self._chg("Arandis", "ADI", "FYAR",
                               {"position": self._pos(0.004)})])}
        msg, tldr = fc.format_comparison({"countries": {}}, new, set(), set(), "L")
        self.assertEqual((msg, tldr), ("", ""))
        self.assertEqual(fc._overall(new)[1], 0)

    def test_tiny_pin_move_and_small_alt_hidden_next_to_real_change(self):
        new = {"countries": self._country(
            "Namibia", "NA", fr24=1, sky=1,
            changed=[self._chg("Arandis", "ADI", "FYAR",
                               {"icao": {"old": "FAAR", "new": "FYAR"},
                                "position": self._pos(0.004),
                                "alt": {"old": 2287, "new": 2286}})])}
        msg, tldr = fc.format_comparison({"countries": {}}, new, set(), set(), "L")
        self.assertIn("\\- ICAO: FAAR → FYAR", msg)
        self.assertNotIn("Position", msg)
        self.assertNotIn("Elevation", msg)
        self.assertIn("1 to update (1 ICAO)", tldr)

    def test_move_at_threshold_is_shown(self):
        new = {"countries": self._country(
            "Namibia", "NA", fr24=1, sky=1,
            changed=[self._chg("Arandis", "ADI", "FYAR",
                               {"position": self._pos(0.05, (1.00045, 1.0)),
                                "alt": {"old": 100, "new": 110}})])}
        msg, _ = fc.format_comparison({"countries": {}}, new, set(), set(), "L")
        self.assertIn("Position moved 50 m ↑ north", msg)
        self.assertIn("Elevation: 100 ft → 110 ft (+10 ft)", msg)

    def test_airport_gaining_a_change_is_reannounced(self):
        old_chg = [self._chg("Bujumbura", "BJM", "HBBA",
                             {"name": {"old": "A", "new": "Bujumbura"}})]
        new_chg = [self._chg("Bujumbura", "BJM", "HBBA",
                             {"name": {"old": "A", "new": "Bujumbura"},
                              "position": self._pos(0.2, (1.0018, 1.0))})]
        old = {"countries": self._country("Burundi", "BI", fr24=1, sky=1, changed=old_chg)}
        new = {"countries": self._country("Burundi", "BI", fr24=1, sky=1, changed=new_chg)}
        msg, tldr = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("**To be updated** (new)", msg)
        self.assertIn('\\- Name: "*A*" → "**Bujumbura**"', msg)
        self.assertIn("Position moved 200 m", msg)
        self.assertIn("1 to update (1 name, 1 pin moved)", tldr)

    def test_airport_with_new_value_for_same_field_is_reannounced(self):
        mk = lambda lat: [self._chg("X", "XXX", "XXXX",
                                    {"position": self._pos(1.0, (lat, 1.0))})]
        old = {"countries": self._country("Burundi", "BI", fr24=1, sky=1, changed=mk(1.01))}
        new = {"countries": self._country("Burundi", "BI", fr24=1, sky=1, changed=mk(1.02))}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("**To be updated** (new)", msg)

    def test_partially_fixed_airport_not_reannounced(self):
        old = {"countries": self._country(
            "Burundi", "BI", fr24=1, sky=1,
            changed=[self._chg("X", "XXX", "XXXX",
                               {"name": {"old": "A", "new": "X"},
                                "icao": {"old": "QQQQ", "new": "XXXX"}})])}
        new = {"countries": self._country(
            "Burundi", "BI", fr24=1, sky=1,
            changed=[self._chg("X", "XXX", "XXXX",
                               {"icao": {"old": "QQQQ", "new": "XXXX"}})])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertNotIn("**To be updated**", msg)

    def test_compass_arrow_before_word_and_east_reads_clearly(self):
        line = fc._position_line((0.0, 0.0), (0.0, 0.01))
        self.assertTrue(line.startswith("Position moved 1.1 km → east: 0, 0 → ["), line)

    def test_updated_null_change_entry_tolerated(self):
        old = {"countries": {}}
        new = {"countries": self._country(
            "Netherlands", "NL", fr24=1, sky=1,
            changed=[self._chg("Rotterdam", "RTM", "EHRD", {"iata": None})])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("~ [Rotterdam]", msg)
        self.assertIn("\\- IATA: — → —", msg)

    def test_updated_empty_value_renders_dash(self):
        old = {"countries": {}}
        new = {"countries": self._country(
            "Netherlands", "NL", fr24=1, sky=1,
            changed=[self._chg("Rotterdam", "RTM", "EHRD",
                               {"icao": {"old": "", "new": "EHRD"}})])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("\\- ICAO: — → EHRD", msg)

    def test_updated_country_move_falls_back_to_full_codes(self):
        old = {"countries": {}}
        new = {"countries": self._country(
            "Congo (Kinshasa)", "CD", fr24=1, sky=1,
            changed=[self._chg("Moved Field", "BZV", "FCBB",
                               {"placeCode": {"old": "CG", "new": "CD"}}, "CD")])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("\\- Country: CG → CD", msg)
        self.assertNotIn("State: CG", msg)

    def test_updated_section_between_added_and_removed(self):
        old = {"countries": {}}
        new = {"countries": self._country(
            "Netherlands", "NL", fr24=2, sky=1,
            added=[self._ap("Schiphol", "AMS", "EHAM")],
            removed=[self._ap("Old Field", "OLD", "EHOF")],
            changed=[self._chg("Rotterdam", "RTM", "EHRD",
                               {"iata": {"old": "QRT", "new": "RTM"}})])}
        msg, _ = fc.format_comparison(old, new, {"OLD"}, {"OLD"}, "L")
        self.assertLess(msg.index("**To be added** (new)"),
                        msg.index("**To be updated** (new)"))
        self.assertLess(msg.index("**To be updated** (new)"),
                        msg.index("**To be removed** (new)"))

    def test_updated_in_both_versions_not_reannounced(self):
        chg = [self._chg("Rotterdam", "RTM", "EHRD",
                         {"iata": {"old": "QRT", "new": "RTM"}})]
        old = {"countries": self._country("Netherlands", "NL", fr24=1, sky=1,
                                          changed=chg)}
        new = {"countries": {**self._country("Netherlands", "NL", fr24=1, sky=1,
                                             changed=chg),
                             **self._country("Brazil", "BR", fr24=1,
                                             added=[self._ap("Novo", "NVO", "SBNV")])}}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("  + [Novo]", msg)
        self.assertNotIn("**To be updated**", msg)
        self.assertNotIn("Rotterdam", msg)

    def test_updated_leaving_counts_as_resolved(self):
        old = {"countries": self._country(
            "Netherlands", "NL", fr24=1, sky=1,
            changed=[self._chg("Rotterdam", "RTM", "EHRD",
                               {"iata": {"old": "QRT", "new": "RTM"}})])}
        new = {"countries": {}}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("✓ 1 resolved this update (see the airports update)", msg)
        self.assertNotIn("Rotterdam", msg)

    def test_skycards_driven_update_is_resolved_not_listed(self):
        # We applied the rename to airports.json — RTM newly appears there —
        # so the changed entry is covered by the airports webhook, not news.
        old = {"countries": {}}
        new = {"countries": self._country(
            "Netherlands", "NL", fr24=1, sky=1,
            changed=[self._chg("Rotterdam", "RTM", "EHRD",
                               {"iata": {"old": "QRT", "new": "RTM"}})])}
        msg, _ = fc.format_comparison(old, new, set(), {"RTM"}, "L")
        self.assertIn("✓ 1 resolved this update", msg)
        self.assertNotIn("**To be updated**", msg)

    def test_deploy_transition_pair_collapses_into_changed(self):
        # First run after the changed_airports deploy: the old-schema file
        # detailed a rename as an add+remove pair; the new file collapses it
        # into one changed record. The pair resolves, the update is news.
        old = {"countries": self._country(
            "United States", "US", fr24=1, sky=1,
            added=[self._ap("McKinney National Airport", "DTX", "KTKI")],
            removed=[self._ap("McKinney Airport", "QQT", "KTKI")])}
        new = {"countries": self._country(
            "United States", "US", fr24=1, sky=1,
            changed=[self._chg("McKinney National Airport", "DTX", "KTKI",
                               {"iata": {"old": "QQT", "new": "DTX"}}, "US-TX")])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("**To be updated** (new)", msg)
        self.assertIn("~ [McKinney National Airport]", msg)
        self.assertIn("✓ 2 resolved this update (see the airports update)", msg)

    def test_updated_only_country_has_worklist_in_overall(self):
        old = {"countries": {}}
        new = {"countries": self._country(
            "Netherlands", "NL", fr24=1, sky=1,
            changed=[self._chg("Rotterdam", "RTM", "EHRD",
                               {"iata": {"old": "QRT", "new": "RTM"}})])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("To be added: 0 · To be updated: 1 · "
                      "To be removed: 0 · 1 countries", msg)

    def test_suppress_when_updates_unchanged(self):
        same = {"countries": self._country(
            "Netherlands", "NL", fr24=1, sky=1,
            changed=[self._chg("Rotterdam", "RTM", "EHRD",
                               {"iata": {"old": "QRT", "new": "RTM"}})])}
        msg, tldr = fc.format_comparison(same, same, set(), set(), "L")
        self.assertEqual(msg, "")
        self.assertEqual(tldr, "")

    def test_old_diffs_without_changed_key_tolerated(self):
        # Git-historical diff files predate changed_airports entirely.
        old = {"countries": self._country("Netherlands", "NL", fr24=1,
                                          added=[self._ap("Schiphol", "AMS", "EHAM")])}
        new = {"countries": self._country(
            "Netherlands", "NL", fr24=1, sky=0,
            added=[self._ap("Schiphol", "AMS", "EHAM")],
            changed=[self._chg("Rotterdam", "RTM", "EHRD",
                               {"iata": {"old": "QRT", "new": "RTM"}})])}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("**To be updated** (new)", msg)
        self.assertIn("~ [Rotterdam]", msg)
        self.assertNotIn("+ [Schiphol]", msg)

    def test_skycards_caught_up_is_resolved_not_listed(self):
        old = {"countries": self._country("Netherlands", "NL", fr24=1,
                                          added=[self._ap("Schiphol", "AMS", "EHAM")])}
        new = {"countries": {}}
        msg, _ = fc.format_comparison(old, new, set(), {"AMS"}, "L")
        self.assertIn("✓ 1 resolved this update (see the airports update)", msg)
        self.assertNotIn("Schiphol", msg)

    def test_still_to_be_added_on_skycards_update(self):
        old = {"countries": self._country("Netherlands", "NL", fr24=1,
                                          added=[self._ap("Schiphol", "AMS", "EHAM")])}
        new = {"countries": self._country("Brazil", "BR", fr24=1,
                                          added=[self._ap("Novo", "NVO", "SBNV")])}
        msg, _ = fc.format_comparison(old, new, set(), {"AMS"}, "L")
        self.assertIn("**Still to be added**", msg)
        self.assertIn("  + [Novo]", msg)

    def test_still_to_be_added_omitted_when_empty(self):
        # Skycards-driven cycle (AMS now present) but nothing left to add.
        old = {"countries": self._country("Netherlands", "NL", fr24=1,
                                          added=[self._ap("Schiphol", "AMS", "EHAM")])}
        new = {"countries": {}}
        msg, _ = fc.format_comparison(old, new, set(), {"AMS"}, "L")
        self.assertIn("✓ 1 resolved this update", msg)
        self.assertNotIn("**Still to be added**", msg)

    def test_count_only_change_section(self):
        old = {"countries": self._country("United States", "US", fr24=10, sky=5)}
        new = {"countries": self._country("United States", "US", fr24=19, sky=5)}
        msg, tldr = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("**Count changes** (not yet detailed)", msg)
        self.assertIn("United States of America +9", msg)
        self.assertNotIn("**Still to be added**", msg)
        self.assertIn("1 count", tldr)

    def test_partial_detailing_reports_undetailed_remainder(self):
        # FR24's count grew by 10 but only 3 airports were detailed on the
        # country page: the other 7 must still show up as a count change.
        old = {"countries": {}}
        new = {"countries": self._country(
            "Central African Republic", "CF", fr24=14, sky=4,
            added=[self._ap_pc("Bambari", "BBY", "FEFM", "CF"),
                   self._ap_pc("Bangassou", "BGU", "FEFG", "CF"),
                   self._ap_pc("Batangafo", "BTG", "FEGF", "CF")])}
        msg, tldr = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("  + [Bambari]", msg)
        self.assertIn("**Count changes** (not yet detailed)", msg)
        self.assertIn("Central African Republic +7", msg)
        self.assertIn("1 count", tldr)

    def test_detailing_backlog_not_shown_as_negative_count(self):
        # The 7-strong backlog gets detailed: those lines appear in the
        # detailed section, so no "-7" count change should accompany them.
        base = [self._ap_pc("Bambari", "BBY", "FEFM", "CF"),
                self._ap_pc("Bangassou", "BGU", "FEFG", "CF"),
                self._ap_pc("Batangafo", "BTG", "FEGF", "CF")]
        more = [self._ap_pc(f"New{i}", f"N{i}A", f"FE{i}", "CF") for i in range(7)]
        old = {"countries": self._country("Central African Republic", "CF",
                                          fr24=14, sky=4, added=base)}
        new = {"countries": self._country("Central African Republic", "CF",
                                          fr24=14, sky=4, added=base + more)}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("  + [New0]", msg)
        self.assertNotIn("**Count changes**", msg)

    def test_backlog_growth_while_detailing_reported(self):
        # 3 of the 7-strong backlog get detailed while FR24's count grows by
        # 2 more: only the genuine growth (+2) is a count change.
        base = [self._ap_pc("Bambari", "BBY", "FEFM", "CF"),
                self._ap_pc("Bangassou", "BGU", "FEFG", "CF"),
                self._ap_pc("Batangafo", "BTG", "FEGF", "CF")]
        more = [self._ap_pc(f"New{i}", f"N{i}A", f"FE{i}", "CF") for i in range(3)]
        old = {"countries": self._country("Central African Republic", "CF",
                                          fr24=14, sky=4, added=base)}
        new = {"countries": self._country("Central African Republic", "CF",
                                          fr24=16, sky=4, added=base + more)}
        msg, _ = fc.format_comparison(old, new, set(), set(), "L")
        self.assertIn("Central African Republic +2", msg)

    def test_suppress_when_nothing_changed(self):
        same = {"countries": self._country("Netherlands", "NL",
                                           added=[self._ap("Schiphol", "AMS", "EHAM")],
                                           fr24=1, sky=0)}
        msg, tldr = fc.format_comparison(same, same, set(), set(), "L")
        self.assertEqual(msg, "")
        self.assertEqual(tldr, "")

    def test_first_run_baseline(self):
        new = {"countries": self._country("Netherlands", "NL",
                                          added=[self._ap("Schiphol", "AMS", "EHAM")])}
        msg, tldr = fc.format_comparison(None, new, set(), set(), "L")
        self.assertIn("airport comparison baseline", msg)
        self.assertIn("To be added: 1 · To be updated: 0 · "
                      "To be removed: 0 · 1 countries", msg)
        self.assertNotIn("**To be added** (new)", msg)
        self.assertNotIn("to update", tldr)

    def test_first_run_baseline_with_updates(self):
        new = {"countries": self._country(
            "Netherlands", "NL", fr24=1, sky=1,
            added=[self._ap("Schiphol", "AMS", "EHAM")],
            changed=[self._chg("Rotterdam", "RTM", "EHRD",
                               {"iata": {"old": "QRT", "new": "RTM"}})])}
        msg, tldr = fc.format_comparison(None, new, set(), set(), "L")
        self.assertIn("To be added: 1 · To be updated: 1 · "
                      "To be removed: 0 · 1 countries", msg)
        self.assertIn("baseline: 1 to add, 1 to update, 0 to remove", tldr)


class ComparisonHelpersTest(unittest.TestCase):
    def _diffs(self, added=None, removed=None, fr24=0, sky=0):
        return {"countries": {"NL": {
            "country_name": "Netherlands", "iso_code": "NL",
            "fr24_count": fr24, "skycards_count": sky,
            "added_airports": added or [], "removed_airports": removed or []}}}

    def test_airport_idents_union_iata_icao(self):
        data = {"rows": [{"iata": "AMS", "icao": "EHAM"}, {"iata": None, "icao": "EHRD"}]}
        self.assertEqual(fc._airport_idents(data), {"AMS", "EHAM", "EHRD"})
        self.assertEqual(fc._airport_idents(None), set())

    def test_cmp_index_keys_by_identity(self):
        diffs = self._diffs(added=[{"name": "A", "iata": "AMS", "icao": "EHAM"},
                                   {"name": "B", "iata": None, "icao": "EHRD"}])
        idx = fc._cmp_index(diffs, "added_airports")
        self.assertEqual(set(idx), {"AMS", "EHRD"})

    def test_classify_fr24_added_is_new_item(self):
        old = {}
        new = {"AMS": {"name": "Schiphol", "iata": "AMS", "icao": "EHAM",
                       "placeCode": "NL", "link": None}}
        new_recs, resolved, sky = fc._classify_side(old, new, set(), set())
        self.assertEqual([r["iata"] for r in new_recs], ["AMS"])
        self.assertEqual((resolved, sky), (0, 0))

    def test_classify_skycards_caught_up_is_resolved(self):
        old = {"AMS": {"name": "Schiphol", "iata": "AMS", "icao": "EHAM",
                       "placeCode": "NL", "link": None}}
        new = {}
        new_recs, resolved, sky = fc._classify_side(old, new, set(), {"AMS"})
        self.assertEqual(new_recs, [])
        self.assertEqual((resolved, sky), (1, 1))

    def test_classify_fr24_dropped_is_resolved_not_skycards(self):
        old = {"AMS": {"name": "X", "iata": "AMS", "icao": "EHAM",
                       "placeCode": "NL", "link": None}}
        new = {}
        new_recs, resolved, sky = fc._classify_side(old, new, set(), set())
        self.assertEqual((resolved, sky), (1, 0))

    def test_count_changes_reports_net_delta(self):
        old = self._diffs(fr24=10, sky=5)
        new = self._diffs(fr24=14, sky=5)
        self.assertEqual(fc._count_changes(old, new, [], []), [("NL", 4)])

    def test_count_changes_reports_undetailed_remainder(self):
        # 4 net new on FR24, only 1 detailed -> the other 3 are a count change.
        det = [{"iata": "AMS", "icao": "EHAM", "placeCode": "NL"}]
        old = {"countries": {}}
        new = self._diffs(added=det, fr24=5, sky=1)
        self.assertEqual(fc._count_changes(old, new, det, []), [("NL", 3)])

    def test_count_changes_offsets_backlog_drain_from_detailing(self):
        # A backlog airport getting detailed is not a count change: its line
        # already appears in the detailed section.
        det = [{"iata": "AMS", "icao": "EHAM", "placeCode": "NL"}]
        old = self._diffs(fr24=5, sky=1)
        new = self._diffs(added=det, fr24=5, sky=1)
        self.assertEqual(fc._count_changes(old, new, det, []), [])

    def test_count_changes_offsets_removal_detailing(self):
        det = [{"iata": "OLD", "icao": "YOLD", "placeCode": "NL"}]
        old = self._diffs(fr24=5, sky=7)
        new = self._diffs(removed=det, fr24=5, sky=7)
        self.assertEqual(fc._count_changes(old, new, [], det), [])

    def test_count_changes_matches_subdivisioned_place_codes(self):
        det = [{"iata": "LAX", "icao": "KLAX", "placeCode": "US-CA"}]
        us = {"country_name": "United States", "iso_code": "US",
              "fr24_count": 10, "skycards_count": 5,
              "added_airports": [], "removed_airports": []}
        old = {"countries": {"US": dict(us)}}
        new = {"countries": {"US": dict(us, added_airports=det)}}
        self.assertEqual(fc._count_changes(old, new, det, []), [])

    def test_overall_counts(self):
        diffs = {"countries": {
            "NL": {"added_airports": [{"iata": "AMS"}], "removed_airports": []},
            "AU": {"added_airports": [], "removed_airports": [{"iata": "OLD"}]},
            "DE": {"added_airports": [{"iata": "BER"}, {"iata": "MUC"}],
                   "removed_airports": []},
            "FR": {"added_airports": [], "removed_airports": [],
                   "changed_airports": [{"iata": "PAR"}]}}}
        self.assertEqual(fc._overall(diffs), (3, 1, 1, 4))

    def test_comparison_tldr_update_clause(self):
        self.assertEqual(
            fc._comparison_tldr(2, 1, 3, 0, 0, 10),
            "Airport comparison: 2 to add · 1 to update · 3 to remove (10 to add in total)")
        # The backlog total is dropped when it equals the listed additions.
        self.assertEqual(fc._comparison_tldr(3, 0, 0, 0, 0, 3),
                         "Airport comparison: 3 to add")
        self.assertEqual(
            fc._comparison_tldr(0, 4, 0, 0, 0, 3, "2 pins moved, 1 ICAO"),
            "Airport comparison: 4 to update (2 pins moved, 1 ICAO) (3 to add in total)")

    def test_change_breakdown_most_common_first(self):
        recs = [{"changes": {"icao": {}, "position": {}}},
                {"changes": {"position": {}, "alt": {}}},
                {"changes": {"name": {}}}]
        self.assertEqual(fc._change_breakdown(recs),
                         "2 pins moved, 1 ICAO, 1 name, 1 elevation")
        self.assertNotIn("to update", fc._comparison_tldr(1, 0, 0, 0, 0, 5))


import io
import json
import tempfile
from contextlib import redirect_stdout


class CliTest(unittest.TestCase):
    def _run(self, argv):
        out = io.StringIO()
        with redirect_stdout(out):
            rc = fc.main(argv)
        return rc, out.getvalue().strip()

    def test_models_cli_writes_message_and_prints_tldr(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.path.join(d, "old.json")
            new = os.path.join(d, "new.json")
            out = os.path.join(d, "msg.md")
            row = {"id": "PC12", "manufacturer": "PILATUS", "name": "PC-12 Eagle",
                   "rareness": 322, "xp": 2610, "mtow": 4740, "maxSpeed": 285,
                   "wingspan": 16.3, "seats": 9, "firstFlight": 1991}
            json.dump({"rows": []}, open(old, "w"))
            json.dump({"rows": [row]}, open(new, "w"))
            rc, tldr = self._run(["--type", "models", "--old", old, "--new", new,
                                  "--link", "L", "--out", out])
            self.assertEqual(rc, 0)
            self.assertEqual(tldr, "Aircraft update: 1 added · 0 updated · 0 removed")
            self.assertIn("`PC12` PILATUS PC-12 Eagle", open(out).read())

    def test_first_run_empty_old_simple_message(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.path.join(d, "old.json")
            new = os.path.join(d, "new.json")
            out = os.path.join(d, "msg.md")
            open(old, "w").write("")  # empty -> first run
            json.dump([{"id": 1, "icao": "DLH", "name": "LH", "placeCode": "DE",
                        "fleet": []}], open(new, "w"))
            rc, tldr = self._run(["--type", "airlines", "--old", old, "--new", new,
                                  "--link", "L", "--out", out])
            self.assertEqual(rc, 0)
            self.assertEqual(tldr, "Fleets data published")
            self.assertIn("Airpedia fleets data published", open(out).read())

    def test_comparison_cli_old_new_airports(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.path.join(d, "old_diff.json")
            new = os.path.join(d, "new_diff.json")
            old_ap = os.path.join(d, "old_ap.json")
            new_ap = os.path.join(d, "new_ap.json")
            out = os.path.join(d, "msg.md")
            country = {"countries": {"NL": {
                "country_name": "Netherlands", "iso_code": "NL",
                "fr24_count": 1, "skycards_count": 0,
                "added_airports": [{"name": "Schiphol", "iata": "AMS", "icao": "EHAM",
                                    "link": "https://www.flightradar24.com/data/airports/ams"}],
                "removed_airports": []}}}
            json.dump({"countries": {}}, open(old, "w"))
            json.dump(country, open(new, "w"))
            json.dump({"rows": []}, open(old_ap, "w"))
            json.dump({"rows": []}, open(new_ap, "w"))
            rc, tldr = self._run(["--type", "comparison", "--old", old, "--new", new,
                                  "--old-airports", old_ap, "--airports", new_ap,
                                  "--link", "L", "--out", out])
            self.assertEqual(rc, 0)
            self.assertIn("1 to add", tldr)
            self.assertIn("**To be added** (new)", open(out).read())

    def test_meta_out_flags_misc_true(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.path.join(d, "old.json")
            new = os.path.join(d, "new.json")
            out = os.path.join(d, "msg.md")
            meta = os.path.join(d, "meta.txt")
            row = {"id": "PC12", "name": "PC-12", "logoId": 1}
            json.dump({"rows": [row]}, open(old, "w"))
            json.dump({"rows": [dict(row, logoId=2)]}, open(new, "w"))
            self._run(["--type", "models", "--old", old, "--new", new,
                       "--link", "L", "--out", out, "--meta-out", meta])
            self.assertEqual(open(meta).read(), "true")

    def test_meta_out_flags_misc_false_for_real_change(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.path.join(d, "old.json")
            new = os.path.join(d, "new.json")
            out = os.path.join(d, "msg.md")
            meta = os.path.join(d, "meta.txt")
            row = {"id": "PC12", "name": "PC-12", "seats": 9}
            json.dump({"rows": [row]}, open(old, "w"))
            json.dump({"rows": [dict(row, seats=10)]}, open(new, "w"))
            self._run(["--type", "models", "--old", old, "--new", new,
                       "--link", "L", "--out", out, "--meta-out", meta])
            self.assertEqual(open(meta).read(), "false")

    def _ap_doc(self, **kw):
        base = {"id": 1, "iata": "AMS", "icao": "EHAM", "name": "AMS",
                "placeCode": "NL"}
        base.update(kw)
        return base

    def test_caption_out_writes_code_breakdown_for_airports(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.path.join(d, "old.json")
            new = os.path.join(d, "new.json")
            out = os.path.join(d, "msg.md")
            cap = os.path.join(d, "cap.txt")
            json.dump({"rows": [self._ap_doc()]}, open(old, "w"))
            json.dump({"rows": [self._ap_doc(),
                                self._ap_doc(id=2, iata="JFK", icao="KJFK",
                                             name="JFK", placeCode="US-NY")]},
                      open(new, "w"))
            rc, tldr = self._run(["--type", "airports", "--old", old, "--new", new,
                                  "--link", "L", "--out", out, "--caption-out", cap])
            self.assertEqual(rc, 0)
            self.assertEqual(tldr, "Airports update: 1 added · 0 updated · 0 removed")
            self.assertEqual(
                open(cap).read().strip(),
                "Airports update: 1 added · 0 updated · 0 removed\n\n"
                "- Added (1): `JFK`\n- Removed (0): none\n\n"
                "Total airports: 2",
            )

    def test_caption_out_writes_summary_for_models(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.path.join(d, "old.json")
            new = os.path.join(d, "new.json")
            out = os.path.join(d, "msg.md")
            cap = os.path.join(d, "cap.txt")
            row = {"id": "PC12", "name": "PC-12", "seats": 9}
            json.dump({"rows": [row]}, open(old, "w"))
            json.dump({"rows": [dict(row, seats=10), {"id": "A20N", "seats": 5}]},
                      open(new, "w"))
            rc, tldr = self._run(["--type", "models", "--old", old, "--new", new,
                                  "--link", "L", "--out", out, "--caption-out", cap])
            self.assertEqual(rc, 0)
            self.assertEqual(
                open(cap).read().strip(),
                "Aircraft update: 1 added · 1 updated · 0 removed\n\n"
                "- Added (1): `A20N`\n- Removed (0): none\n\n"
                "Total aircraft: 2",
            )

    def test_caption_out_falls_back_to_tldr_for_misc(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.path.join(d, "old.json")
            new = os.path.join(d, "new.json")
            out = os.path.join(d, "msg.md")
            cap = os.path.join(d, "cap.txt")
            row = {"id": "PC12", "name": "PC-12", "logoId": 1}
            json.dump({"rows": [row]}, open(old, "w"))
            json.dump({"rows": [dict(row, logoId=2)]}, open(new, "w"))
            rc, tldr = self._run(["--type", "models", "--old", old, "--new", new,
                                  "--link", "L", "--out", out, "--caption-out", cap])
            self.assertEqual(rc, 0)
            self.assertEqual(open(cap).read().strip(), tldr)


if __name__ == "__main__":
    unittest.main()
