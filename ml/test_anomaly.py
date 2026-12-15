import json
from datetime import date, timedelta

import anomaly as an


def make(values, start=date(2026, 11, 1)):
    return [(start + timedelta(days=i), v) for i, v in enumerate(values)]


QUIET = [
    0.03,
    0.04,
    0.03,
    0.05,
    0.03,
    0.04,
    0.03,
    0.03,
    0.04,
    0.05,
    0.03,
    0.04,
    0.03,
    0.04,
]


def test_quiet_series_has_no_findings():
    assert an.detect(make(QUIET * 2)) == []


def test_single_spike_is_flagged():
    series = make([*QUIET, 0.9])
    found = an.detect(series)
    assert [f.day for f in found] == ["2026-11-15"]
    assert found[0].cost == 0.9


def test_forgotten_task_is_flagged_on_every_leak_day():
    # the real incident: ~0.45 $/day for 3 days after a quiet baseline
    series = make([*QUIET, 0.45, 0.46, 0.44])
    assert [f.day for f in an.detect(series)] == [
        "2026-11-15",
        "2026-11-16",
        "2026-11-17",
    ]


def test_cents_level_noise_is_ignored_even_if_relatively_large():
    # 0.03 -> 0.15 is 5x but only 12 cents: below the absolute floor
    assert an.detect(make([*QUIET, 0.15])) == []


def test_short_history_gives_no_findings():
    assert an.detect(make([0.03, 0.03, 0.9])) == []


def test_busy_account_needs_a_bigger_jump():
    busy = [10, 11, 9, 10, 12, 10, 11, 10, 9, 10]
    assert an.detect(make([*busy, 12])) == []
    assert an.detect(make([*busy, 25]))


def test_burn_rate_projects_month_end():
    series = make([1.0] * 10)  # 10 $ in 10 days of November (30 days)
    burn = an.burn_rate(series, 30)
    assert burn["projected"] == 30.0 and burn["over"] is False
    assert an.burn_rate(series, 25)["over"] is True


def test_burn_rate_empty_series():
    assert an.burn_rate([], 30) is None


def test_parse_long_csv(tmp_path):
    f = tmp_path / "long.csv"
    f.write_text(
        'date,cost\n2026-11-01,0.5\n2026-11-02,"$1,000.25"\n', encoding="utf-8"
    )
    data = an.parse_csv(f)
    assert data["TOTAL"][1][1] == 1000.25


def test_parse_long_csv_with_services(tmp_path):
    f = tmp_path / "svc.csv"
    f.write_text(
        "date,service,cost\n2026-11-01,ECS,1\n2026-11-01,ECR,0.5\n", encoding="utf-8"
    )
    data = an.parse_csv(f)
    assert data["ECS"][0][1] == 1.0 and data["ECR"][0][1] == 0.5


def test_parse_wide_csv_like_cost_explorer(tmp_path):
    f = tmp_path / "wide.csv"
    f.write_text(
        '"Service","2026-11-01","2026-11-02","Service total"\n'
        '"Amazon ECS","0.1","0.2","0.3"\n'
        '"Total costs","0.5","0.7","1.2"\n',
        encoding="utf-8-sig",
    )
    data = an.parse_csv(f)
    assert [c for _, c in data["TOTAL"]] == [0.5, 0.7]
    assert [c for _, c in data["Amazon ECS"]] == [0.1, 0.2]


def test_wide_csv_without_total_row_sums_services(tmp_path):
    f = tmp_path / "w2.csv"
    f.write_text("Service,2026-11-01\nA,1\nB,2\n", encoding="utf-8")
    assert an.parse_csv(f)["TOTAL"][0][1] == 3.0


def test_empty_csv(tmp_path):
    f = tmp_path / "e.csv"
    f.write_text("", encoding="utf-8")
    assert an.parse_csv(f) == {}


def test_cli_exit_codes(tmp_path):
    days = [date(2026, 11, 1) + timedelta(days=i) for i in range(18)]
    values = [*QUIET, 0.45, 0.46, 0.44, 0.45]
    quiet_csv = tmp_path / "quiet.csv"
    quiet_csv.write_text(
        "date,cost\n" + "".join(f"{d},{v}\n" for d, v in zip(days, QUIET + [0.03] * 4)),
        encoding="utf-8",
    )
    leak_csv = tmp_path / "leak.csv"
    leak_csv.write_text(
        "date,cost\n" + "".join(f"{d},{v}\n" for d, v in zip(days, values)),
        encoding="utf-8",
    )
    out_md, out_json = tmp_path / "r.md", tmp_path / "r.json"
    assert an.main(["--csv", str(quiet_csv)]) == 0
    code = an.main(
        ["--csv", str(leak_csv), "--out-md", str(out_md), "--out-json", str(out_json)]
    )
    assert code == 1
    assert "Maliyet anomalisi" in out_md.read_text(encoding="utf-8")
    assert json.loads(out_json.read_text(encoding="utf-8"))["recent"]


def test_cli_rejects_empty_input(tmp_path):
    f = tmp_path / "e.csv"
    f.write_text("", encoding="utf-8")
    assert an.main(["--csv", str(f)]) == 2


def test_old_findings_do_not_fail_the_run():
    values = [*QUIET, 0.9, *QUIET]
    result = an.analyse({"TOTAL": make(values)}, 30, recent_days=3)
    assert result["findings"] and result["recent"] == []


def test_parse_one_row_per_day_turkish_console(tmp_path):
    f = tmp_path / "rows.csv"
    f.write_text(
        '"Hizmet","Amazon Elastic Container Service","EC2 - Other","Hizmet toplam"\n'
        '"2026-11-01","0,10","0,02","0,12"\n'
        '"2026-11-02","0.20","0.03","0.23"\n'
        '"Hizmet toplam","0.30","0.05","0.35"\n',
        encoding="utf-8-sig",
    )
    data = an.parse_csv(f)
    assert set(data) == {"TOTAL", "Amazon Elastic Container Service", "EC2 - Other"}
    assert [c for _, c in data["Amazon Elastic Container Service"]] == [0.1, 0.2]
    assert [c for _, c in data["TOTAL"]] == [0.12, 0.23]


def test_rows_layout_without_total_column_sums_services(tmp_path):
    f = tmp_path / "rows2.csv"
    f.write_text("Service,A,B\n2026-11-01,1,2\n2026-11-02,3,4\n", encoding="utf-8")
    assert [c for _, c in an.parse_csv(f)["TOTAL"]] == [3.0, 7.0]


def test_money_formats():
    assert an._money("$1,234.56") == 1234.56
    assert an._money("0,45") == 0.45
    assert an._money("") == 0.0
    assert an._money("abc") == 0.0


def test_cli_creates_missing_output_folder(tmp_path):
    f = tmp_path / "q.csv"
    f.write_text(
        "date,cost\n" + "".join(f"2026-11-{d:02d},0.03\n" for d in range(1, 10))
    )
    out = tmp_path / "new" / "folder" / "r.md"
    assert an.main(["--csv", str(f), "--out-md", str(out)]) == 0
    assert out.exists()


def test_service_names_lose_the_dollar_suffix(tmp_path):
    f = tmp_path / "s.csv"
    f.write_text(
        '"Hizmet","Elastic Container Service($)","Toplam maliyetler($)"\n'
        '"2026-11-01","0.1","0.1"\n',
        encoding="utf-8",
    )
    assert set(an.parse_csv(f)) == {"Elastic Container Service", "TOTAL"}


def test_tax_lump_is_not_an_anomaly_but_stays_in_the_bill():
    tax = [0.27, *[0.0] * 14]  # posted in one lump on day 1
    ecs = [0.03] * 15
    data = {
        "Tax": make(tax),
        "Elastic Container Service": make(ecs),
        "TOTAL": make([e + t for e, t in zip(ecs, tax)]),
    }
    result = an.analyse(data, 30, recent_days=30)
    assert result["findings"] == []
    assert result["burn"]["spent"] == round(sum(ecs) + sum(tax), 2)
