from rkc.simulate import Simulator, T0
from rkc.state import RaceState
from rkc.protocol import parse_frame

COLS = {"sta": "1", "rk": "2", "no": "3", "dr": "4", "llp": "5", "blp": "6",
        "gap": "7", "int": "8", "tlp": "9", "otr": "10", "pit": "11"}


def grid(rows: dict[str, tuple[str, str]], cols=COLS, tlp="0"):
    head = "".join(f'<td data-id="c{c}" data-type="{k}"></td>' for k, c in cols.items())
    body = ""
    for row, (kart, name) in rows.items():
        cells = ""
        for k, c in cols.items():
            val = {"no": kart, "dr": name, "rk": "1", "tlp": tlp, "pit": "0"}.get(k, "")
            cells += (f'<td><div data-id="r{row}c{c}">{val}</div></td>' if k == "no"
                      else f'<td data-id="r{row}c{c}">{val}</td>')
        body += f'<tr data-id="r{row}">{cells}</tr>'
    return f'<tbody><tr data-id="r0" class="head">{head}</tr>{body}</tbody>'


def snapshot(rows, countdown=600000, tlp="0"):
    return f"init|r|\ntitle1||E\ntitle2||S\ndyn1|countdown|{countdown}\nlight|lg|\ngrid||{grid(rows, tlp=tlp)}\nmsg||"


def test_countdown_is_decremented_from_reception_time():
    s = RaceState()
    s.apply_frame(snapshot({"1": ("7", "Alpha")}, 600000), 1000.0)
    assert s.remaining_s(1000.0) == 600.0
    assert abs(s.remaining_s(1030.5) - 569.5) < 1e-6
    s.apply_frame("dyn1|countdown|500000", 1100.0)
    assert abs(s.remaining_s(1110.0) - 490.0) < 1e-6
    assert s.remaining_s(5000.0) == 0.0


def test_laps_stints_and_pits_from_events():
    s = RaceState()
    s.apply_frame(snapshot({"1": ("7", "Alpha [0:00]")}), 0.0)
    s.apply_frame("r1|*|65000", 65.0)          # premier tour sans *out : démarre le 1er relais
    s.apply_frame("r1|*|66000", 131.0)
    t = s.teams["1"]
    assert t.name == "Alpha" and t.laps_count == 2 and len(t.stints) == 1
    assert t.stints[0].estimated and abs(t.stints[0].start_ts - 0.0) < 1e-6
    s.apply_frame("r1|*in|0", 140.0)
    assert t.in_pit and t.pits_count == 1 and t.stints[0].end_ts == 140.0
    s.apply_frame("r1|*in|0", 141.0)            # doublon ignoré
    assert t.pits_count == 1
    s.apply_frame("r1|*out|0", 200.0)
    assert not t.in_pit and t.pit_durations == [60.0] and len(t.stints) == 2
    s.apply_frame("r1|*|120000", 260.0)         # tour de sortie : valide mais pas "ok"
    s.apply_frame("r1|*|66500", 326.5)
    t = s.teams["1"]
    assert [l.pit for l in t.laps] == [False, False, True, False]
    assert t.ok_lap_times() == [65000, 66000, 66500]
    assert t.avg_last(5) == (65000 + 66000 + 66500) / 3
    assert t.laps_count == 4


def test_empty_star_falls_back_to_llp_cell():
    # Observé sur Cap Karting : `r<row>|*||` vide, le temps arrive avant dans la colonne llp (c5 ici)
    s = RaceState()
    s.apply_frame(snapshot({"1": ("7", "Alpha")}), 0.0)
    s.apply_frame("r1|*||", 1.0)                              # signal de départ : pas de temps, ignoré
    assert s.teams["1"].laps_count == 0
    s.apply_frame("r1c5|tn|1:22.067\nr1c9|in|0:01\nr1|*||", 83.0)
    s.apply_frame("r1c5|ti|1:21.500\nr1|*||", 165.0)
    s.apply_frame("r1|*||", 166.0)                            # `*` en double sans nouveau temps : pas de tour fantôme
    t = s.teams["1"]
    assert [l.ms for l in t.laps] == [82067, 81500]
    assert t.laps_count == 2 and t.last_lap_ms == 81500 and t.best_lap_ms() == 81500
    s.apply_frame("r1c5|tn|1:30.000\nr1|*|88000", 255.0)     # `*` rempli reste prioritaire, sans double compte
    s.apply_frame("r1|*||", 256.0)
    assert [l.ms for l in t.laps] == [82067, 81500, 88000]


def test_snapshot_llp_is_not_counted_as_a_lap():
    s = RaceState()
    g = grid({"1": ("7", "Alpha")}).replace('data-id="r1c5"></td>', 'data-id="r1c5">1:20.000</td>')
    s.apply_frame(f"init|r|\ngrid||{g}", 0.0)
    s.apply_frame("r1|*||", 1.0)
    assert s.teams["1"].laps_count == 0


def test_lap_filter_and_set_filter():
    s = RaceState(lap_filter=(30000, 300000))
    s.apply_frame(snapshot({"1": ("7", "A")}), 0)
    s.apply_frame("r1|*|20000\nr1|*|400000\nr1|*|70000", 1)
    t = s.teams["1"]
    assert [l.valid for l in t.laps] == [False, False, True]
    assert t.laps_count == 3                    # un tour hors filtre reste un tour
    s.set_lap_filter(10000, 500000)
    assert all(l.valid for l in t.laps)


def test_position_sent_twice_is_not_double_counted():
    s = RaceState()
    s.apply_frame(snapshot({"1": ("7", "A"), "2": ("8", "B")}), 0)
    s.apply_frame("r2|#|1\nr2c2|rk|1\nr1|#|2\nr1c2|rk|2", 1)
    assert s.teams["2"].position == 1 and s.teams["1"].position == 2


def test_drteam_updates_driver_and_new_stint_uses_it():
    s = RaceState()
    s.apply_frame(snapshot({"1": ("7", "A")}), 0)
    s.apply_frame("r1|*out|0\nr1c4|drteam|Alice [0:00]", 1)
    t = s.teams["1"]
    assert t.driver_name == "Alice" and t.stints[0].driver == "Alice"
    s.apply_frame("r1|*|70000\nr1|*in|0\nr1c4|drteam|Bob [0:00]\nr1|*out|0", 80)
    assert [x.driver for x in t.stints] == ["Alice", "Bob"]


def test_manual_driver_override():
    s = RaceState()
    s.apply_frame(snapshot({"1": ("7", "A")}), 0)
    s.apply_frame("r1|*out|0", 1)
    assert s.set_driver_override("1", "Carla")
    t = s.teams["1"]
    assert t.driver_name == "Carla" and t.stints[0].driver == "Carla"
    s.apply_frame("r1c4|drteam|Alice [0:00]", 2)   # l'override manuel reste prioritaire
    assert t.driver_name == "Carla"
    assert not s.set_driver_override("999", "X")


def test_column_ids_are_taken_from_header_each_time():
    other = {"sta": "5", "rk": "1", "no": "9", "dr": "2", "llp": "3", "blp": "4",
             "gap": "6", "int": "7", "tlp": "8", "otr": "10", "pit": "11"}
    s = RaceState()
    s.apply_frame(f"init|r|\ngrid||{grid({'1': ('7', 'A')}, other)}", 0)
    s.apply_frame("r1c8|llp|5", 1)             # c8 = tlp ici
    assert s.teams["1"].laps_count == 5


def test_new_snapshot_resets_other_session_but_keeps_history_on_reconnect():
    s = RaceState()
    s.apply_frame(snapshot({"1": ("7", "A")}), 0)
    s.apply_frame("r1|*out|0\nr1|*|70000\nr1|*|71000", 150)
    # reconnexion, même session : l'historique est conservé
    s.apply_frame(snapshot({"1": ("7", "A")}, tlp="2"), 200)
    assert s.teams["1"].laps_count == 2 and len(s.teams["1"].stints) == 1
    # autre session : reset complet
    s.apply_frame("init|r|\ntitle1||E\ntitle2||AUTRE\ngrid||" + grid({"1": ("7", "A")}), 300)
    assert s.teams["1"].laps_count == 0 and not s.teams["1"].stints


def test_garbage_does_not_crash():
    s = RaceState()
    s.apply_frame("n'importe|quoi\n|||\nr1c|x|y\nrX|*|abc\nr5|*|12\nr7c3|drteam|", 0)
    s.apply_frame("\n", 1)
    s.apply_frame("", 2)
    s.apply_frame("grid||<tbody><tr><td>cassé", 3)
    assert s.errors == 0


def test_find_team_by_name_then_kart():
    s = RaceState()
    s.apply_frame(snapshot({"1": ("7", "Kinshasa Racing Club"), "2": ("8", "Autre")}), 0)
    assert s.find_team("kinshasa racing club").row == "1"
    assert s.find_team("Kinshasa").row == "1"
    assert s.find_team("introuvable") is None
    assert s.find_team("introuvable", "8").row == "2"


def test_full_simulated_race_consistency():
    sim = Simulator(n_teams=10, duration_s=4 * 3600, seed=7, reconnect_at=[3000, 9000])
    frames = sim.run()
    s = RaceState()
    for ts, text in frames:
        s.apply_frame(text, ts)
    assert s.errors == 0
    assert s.remaining_s(T0 + 4 * 3600 + 10) == 0
    for st in sim.teams:
        t = s.teams[st.row]
        assert t.laps_count == st.laps, st.name
        assert t.pits_count == st.pits, st.name
        assert len(t.stints) == st.pits + 1
        assert t.position == st.pos
        assert t.name == st.name
        assert len(t.laps) == st.laps
