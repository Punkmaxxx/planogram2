"""API tests for the editor surface."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from planogram.main import create_app

PRODUCT_SQL = (
    "insert into product (code, upc, brand, description, category, format, source_url,"
    " width_mm, height_mm, depth_mm, weight_g, verified, needs_barcode)"
    " values (?, '', 'B', 'D', 'C', '', '', ?, ?, ?, ?, ?, 0)"
)


def client_for(tmp_path: Path) -> TestClient:
    path = tmp_path / "t.db"
    app = create_app(path)
    conn = sqlite3.connect(path)
    conn.execute(PRODUCT_SQL, ("A1", 100, 200, 50, 500, 0))
    conn.execute(PRODUCT_SQL, ("A2", None, None, None, None, 1))
    conn.commit()
    conn.close()
    return TestClient(app)


def fixture_with_shelf(client: TestClient) -> tuple[int, int]:
    fixture = client.post(
        "/api/v1/fixtures", json={"name": "F", "width_mm": 1000, "height_mm": 2000}
    )
    assert fixture.status_code == 201
    fixture_id = fixture.json()["id"]
    shelf = client.post(f"/api/v1/fixtures/{fixture_id}/shelves", json={"elevation_mm": 1200})
    assert shelf.status_code == 201
    return fixture_id, shelf.json()["id"]


def test_create_fixture_and_read_layout(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    fixture_id, _ = fixture_with_shelf(client)
    body = client.get(f"/api/v1/fixtures/{fixture_id}").json()
    assert body["fixture"]["status"] == "draft"
    assert body["shelves"][0]["placements"] == []


def test_placement_reports_units(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    _, shelf_id = fixture_with_shelf(client)
    response = client.post(
        f"/api/v1/shelves/{shelf_id}/placements",
        json={"product_code": "A1", "x_mm": 0, "facings": 2},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["extent_mm"] == 100
    assert body["units_deep"] == 12
    assert body["total_units"] == 24


def test_overlap_is_problem_json(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    _, shelf_id = fixture_with_shelf(client)
    client.post(f"/api/v1/shelves/{shelf_id}/placements", json={"product_code": "A1", "x_mm": 0})
    response = client.post(
        f"/api/v1/shelves/{shelf_id}/placements", json={"product_code": "A1", "x_mm": 50}
    )
    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "PLACEMENT_OVERLAP"


def test_dimless_product_rejected(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    _, shelf_id = fixture_with_shelf(client)
    response = client.post(
        f"/api/v1/shelves/{shelf_id}/placements", json={"product_code": "A2"}
    )
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_MEASUREMENT"


def test_approve_blocked_by_hard_rule(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    fixture_id, shelf_id = fixture_with_shelf(client)
    client.post("/api/v1/rules", json={"kind": "max_facings", "severity": "hard", "param": 1})
    client.post(f"/api/v1/shelves/{shelf_id}/placements", json={"product_code": "A1", "facings": 3})
    response = client.post(f"/api/v1/fixtures/{fixture_id}/approve")
    assert response.status_code == 409
    assert response.json()["code"] == "RULE_BLOCKED"


def test_approve_passes_with_soft_rule(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    fixture_id, shelf_id = fixture_with_shelf(client)
    client.post("/api/v1/rules", json={"kind": "max_facings", "severity": "soft", "param": 1})
    client.post(f"/api/v1/shelves/{shelf_id}/placements", json={"product_code": "A1", "facings": 3})
    response = client.post(f"/api/v1/fixtures/{fixture_id}/approve")
    assert response.status_code == 200
    assert response.json()["status"] == "approved"


def test_edit_demotes_approved_fixture(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    fixture_id, shelf_id = fixture_with_shelf(client)
    assert client.post(f"/api/v1/fixtures/{fixture_id}/approve").json()["status"] == "approved"
    client.patch(f"/api/v1/shelves/{shelf_id}", json={"depth_mm": 500})
    assert client.get(f"/api/v1/fixtures/{fixture_id}").json()["fixture"]["status"] == "draft"


def test_delete_placement(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    fixture_id, shelf_id = fixture_with_shelf(client)
    placement_id = client.post(
        f"/api/v1/shelves/{shelf_id}/placements", json={"product_code": "A1"}
    ).json()["id"]
    assert client.delete(f"/api/v1/placements/{placement_id}").status_code == 204
    body = client.get(f"/api/v1/fixtures/{fixture_id}").json()
    assert body["shelves"][0]["placements"] == []


def test_rule_param_bounds(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    assert client.post("/api/v1/rules", json={"kind": "max_facings", "param": 9}).status_code == 422


def test_pending_measurements_excludes_verified(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    rows = client.get("/api/v1/products/pending-measurements").json()
    assert [row["code"] for row in rows] == ["A1"]


def test_default_rules_are_seeded(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    kinds = [rule["kind"] for rule in client.get("/api/v1/rules").json()]
    assert len(kinds) == 7
    assert len(set(kinds)) == 7


def test_post_rule_upserts_by_kind(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    client.post("/api/v1/rules", json={"kind": "max_facings", "severity": "hard", "param": 2})
    rules = [r for r in client.get("/api/v1/rules").json() if r["kind"] == "max_facings"]
    assert len(rules) == 1
    assert rules[0]["param"] == 2
    assert rules[0]["severity"] == "hard"


def test_autofill_excludes_dimless_and_stores_proposal(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    _, shelf_id = fixture_with_shelf(client)
    response = client.post(f"/api/v1/shelves/{shelf_id}/autofill", json={"seed": 1})
    assert response.status_code == 201
    codes = [item["code"] for item in response.json()["items"]]
    assert "A1" in codes
    assert "A2" not in codes


def test_apply_creates_placements(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    fixture_id, shelf_id = fixture_with_shelf(client)
    proposal = client.post(f"/api/v1/shelves/{shelf_id}/autofill", json={"seed": 1}).json()
    response = client.post(f"/api/v1/proposals/{proposal['proposal_id']}/apply", json={})
    assert response.status_code == 200
    assert response.json()["applied"] == len(proposal["items"])
    body = client.get(f"/api/v1/fixtures/{fixture_id}").json()
    assert body["shelves"][0]["placements"]


def test_apply_twice_is_rejected(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    _, shelf_id = fixture_with_shelf(client)
    proposal = client.post(f"/api/v1/shelves/{shelf_id}/autofill", json={"seed": 1}).json()
    client.post(f"/api/v1/proposals/{proposal['proposal_id']}/apply", json={})
    again = client.post(f"/api/v1/proposals/{proposal['proposal_id']}/apply", json={})
    assert again.status_code == 409


def test_apply_revalidates_against_current_shelf(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    _, shelf_id = fixture_with_shelf(client)
    proposal = client.post(f"/api/v1/shelves/{shelf_id}/autofill", json={"seed": 1}).json()
    first = proposal["items"][0]
    client.post(
        f"/api/v1/shelves/{shelf_id}/placements",
        json={"product_code": "A1", "x_mm": first["x_mm"]},
    )
    response = client.post(f"/api/v1/proposals/{proposal['proposal_id']}/apply", json={})
    skipped = {entry["code"] for entry in response.json()["skipped"]}
    assert "A1" in skipped


def test_index_is_served(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    response = client.get("/")
    assert response.status_code == 200
    assert "Planogram" in response.text


def test_fixtures_are_listed(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    fixture_with_shelf(client)
    assert len(client.get("/api/v1/fixtures").json()) == 1


def test_catalogue_filters_and_marks_placeable(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    body = client.get("/api/v1/catalogue?q=D").json()
    by_code = {item["code"]: item for item in body}
    assert by_code["A1"]["placeable"] is True
    assert by_code["A2"]["placeable"] is False
    assert client.get("/api/v1/catalogue?brand=Nobody").json() == []


def test_facets_exclude_blanks(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    body = client.get("/api/v1/facets").json()
    assert body["brands"] == ["B"]
    assert body["categories"] == ["C"]


def two_placements(client: TestClient, shelf_id: int) -> tuple[int, int]:
    first = client.post(
        f"/api/v1/shelves/{shelf_id}/placements", json={"product_code": "A1", "x_mm": 0}
    ).json()
    second = client.post(
        f"/api/v1/shelves/{shelf_id}/placements", json={"product_code": "A1", "x_mm": 200}
    ).json()
    return first["id"], second["id"]


def test_layout_alias_matches_fixture(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    fixture_id, _ = fixture_with_shelf(client)
    assert client.get(f"/api/v1/fixtures/{fixture_id}/layout").json() == (
        client.get(f"/api/v1/fixtures/{fixture_id}").json()
    )


def test_findings_endpoint_returns_list(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    _, shelf_id = fixture_with_shelf(client)
    assert client.get(f"/api/v1/shelves/{shelf_id}/findings").json() == []


def test_clear_shelf(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    fixture_id, shelf_id = fixture_with_shelf(client)
    two_placements(client, shelf_id)
    assert client.delete(f"/api/v1/shelves/{shelf_id}/placements").status_code == 204
    body = client.get(f"/api/v1/fixtures/{fixture_id}").json()
    assert body["shelves"][0]["placements"] == []


def test_auto_space_packs_left(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    _, shelf_id = fixture_with_shelf(client)
    first, second = two_placements(client, shelf_id)
    body = client.post(f"/api/v1/shelves/{shelf_id}/auto-space").json()
    xs = {p["id"]: p["x_mm"] for p in body["placements"]}
    assert xs[first] == 0
    assert xs[second] == 100


def test_move_before_id(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    _, shelf_id = fixture_with_shelf(client)
    first, second = two_placements(client, shelf_id)
    body = client.post(f"/api/v1/placements/{second}/move", json={"before_id": first}).json()
    assert [p["id"] for p in body["placements"]] == [second, first]


def test_move_delta_to_end(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    _, shelf_id = fixture_with_shelf(client)
    first, second = two_placements(client, shelf_id)
    body = client.post(f"/api/v1/placements/{first}/move", json={"delta": 999}).json()
    assert [p["id"] for p in body["placements"]] == [second, first]


def test_swap(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    _, shelf_id = fixture_with_shelf(client)
    first, second = two_placements(client, shelf_id)
    body = client.post(f"/api/v1/placements/{first}/swap", json={"other_id": second}).json()
    assert [p["id"] for p in body["placements"]] == [second, first]


def test_delete_fixture(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    fixture_id, _ = fixture_with_shelf(client)
    assert client.delete(f"/api/v1/fixtures/{fixture_id}").status_code == 204
    assert client.get(f"/api/v1/fixtures/{fixture_id}").status_code == 404


def test_measure_by_id_marks_verified(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    item = client.get("/api/v1/catalogue?q=D").json()
    bare = next(row for row in item if row["code"] == "A2")
    response = client.patch(
        f"/api/v1/products/{bare['id']}/measurements",
        json={"width_mm": 10, "height_mm": 10, "depth_mm": 10, "weight_g": 10},
    )
    assert response.status_code == 200
    assert client.get("/api/v1/catalogue?q=D").json()[0]["placeable"] is True


def test_exports(tmp_path: Path) -> None:
    client = client_for(tmp_path)
    fixture_id, shelf_id = fixture_with_shelf(client)
    two_placements(client, shelf_id)
    csv_response = client.get(f"/api/v1/fixtures/{fixture_id}/export.csv")
    assert csv_response.status_code == 200
    assert "A1" in csv_response.text
    pack = client.get(f"/api/v1/fixtures/{fixture_id}/pack.html")
    assert pack.status_code == 200
    assert "A1" in pack.text


def test_pending_measurements_orders_estimates_first(tmp_path: Path) -> None:
    path = tmp_path / "t.db"
    app = create_app(path)
    conn = sqlite3.connect(path)
    sql = (
        "insert into product (code, upc, brand, description, category, format, source_url,"
        " width_mm, height_mm, depth_mm, weight_g, verified, needs_barcode, dim_source)"
        " values (?, '', 'B', 'D', 'C', ?, '', 100, 200, 50, 500, 0, 0, ?)"
    )
    conn.execute(sql, ("M1", "box12", "measured"))
    conn.execute(sql, ("D1", "box12", "default"))
    conn.execute(sql, ("W1", "box12", "word"))
    conn.execute(sql, ("U1", "box12", "unknown"))
    conn.execute(PRODUCT_SQL, ("A1", 100, 200, 50, 500, 0))
    conn.commit()
    conn.close()
    client = TestClient(app)
    codes = [row["code"] for row in client.get("/api/v1/products/pending-measurements").json()]
    assert codes == ["D1", "W1", "U1", "M1", "A1"]
