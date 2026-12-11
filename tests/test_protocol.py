from rkc.protocol import parse_frame, parse_grid, parse_subject
from rkc.util import clean_text, parse_gap, parse_time_s, split_member, norm_name, parse_int


def test_parse_frame_basic_and_keepalive():
    assert parse_frame("\n") == []
    msgs = parse_frame("init|r|\nr12|*|65432\nr12c4|drteam|Nom [1:05]\n")
    assert [(m.subject, m.key, m.value) for m in msgs] == [
        ("init", "r", ""), ("r12", "*", "65432"), ("r12c4", "drteam", "Nom [1:05]")]


def test_parse_frame_value_with_pipe_and_multiline_html():
    msgs = parse_frame("grid||<tbody>\n<tr><td>a|b</td></tr>\n</tbody>\nmsg||hi")
    assert msgs[0].subject == "grid" and "a|b" in msgs[0].value and msgs[0].value.endswith("</tbody>")
    assert msgs[1].subject == "msg"


def test_parse_subject():
    assert parse_subject("r12c4") == ("12", "4")
    assert parse_subject("r12") == ("12", None)
    assert parse_subject("title1") is None


GRID = ('<tbody><tr data-id="r0" class="head"><td data-id="c7" data-type="sta"></td>'
        '<td data-id="c3" data-type="no">Kart</td><td data-id="c9" data-type="dr">Equipe</td>'
        '<td data-id="c1" data-type="rk">Clt</td><td data-id="c2" data-type="zzz">?</td></tr>'
        '<tr data-id="r123"><td data-id="r123c7"></td><td><div data-id="r123c3">42</div></td>'
        '<td data-id="r123c9">Les <b>Rapides</b> [0:12]</td><td data-id="r123c1">1</td><td>x</td></tr></tbody>')


def test_parse_grid_columns_are_not_hardcoded():
    g = parse_grid(GRID)
    assert g.columns == {"7": "sta", "3": "no", "9": "dr", "1": "rk", "2": "zzz"}
    row = g.rows[0]
    assert row.row == "123"
    assert row.cells["3"] == "42"          # data-id sur le div enfant
    assert row.cells["9"] == "Les Rapides [0:12]"
    assert row.cells["2"] == "x"           # repli sur l'index de l'en-tête


def test_util_parsers():
    assert split_member("Jean Dupont [12:05]") == ("Jean Dupont", 725)
    assert split_member("Sans suffixe") == ("Sans suffixe", None)
    assert parse_time_s("1:05.123") == 65.123
    assert parse_time_s("+1,5") == 1.5
    assert parse_time_s("Tour 12") is None
    assert parse_gap("2 Tours") == (None, 2)
    assert parse_gap("1 Tour") == (None, 1)
    assert parse_gap("+3.250") == (3.25, None)
    assert parse_gap("") == (None, None)
    assert parse_int("12") == 12 and parse_int("1:02") is None
    assert norm_name("  Équipe-Démo ") == "equipe demo"
    assert clean_text("<b>a&amp;b</b>  c") == "a&b c"
