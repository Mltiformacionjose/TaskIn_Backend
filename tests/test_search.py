"""GET /search (paleta de comandos Ctrl+K, 2026-12-01): solo lo de las listas de las que soy miembro."""

API = "/api/v1"


def _list(client, name: str, list_type: str = "personal") -> int:
    response = client.post(f"{API}/lists", json={"name": name, "description": None, "list_type": list_type})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _task(client, list_id: int, title: str, due: str | None = None) -> int:
    response = client.post(
        f"{API}/lists/{list_id}/tasks",
        json={"title": title, "description": None, "due_date": due, "assignee_ids": []},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _search(client, q: str) -> dict:
    response = client.get(f"{API}/search", params={"q": q})
    assert response.status_code == 200, response.text
    return response.json()


def test_finds_my_lists_and_the_tasks_of_shared_lists_case_insensitively(api) -> None:
    ana, bruno = api.person("ana"), api.person("bruno")
    shared = _list(ana, "Viaje a Roma", "shared")
    invitation = ana.post(f"{API}/lists/{shared}/invitations", json={"identifier": "bruno"}).json()
    assert bruno.post(f"{API}/invitations/{invitation['id']}/accept").status_code == 200
    _task(ana, shared, "Comprar billetes de avión", "2026-12-20")

    found = _search(bruno, "ROMA")
    assert [(l["name"], l["list_type"]) for l in found["lists"]] == [("Viaje a Roma", "shared")]
    found = _search(bruno, "billetes")
    assert [(t["title"], t["list_name"], t["due_date"]) for t in found["tasks"]] == [
        ("Comprar billetes de avión", "Viaje a Roma", "2026-12-20")
    ]


def test_never_returns_lists_or_tasks_of_other_people(api) -> None:
    ana, carla = api.person("ana"), api.person("carla")
    private = _list(ana, "Secreto de Ana")
    _task(ana, private, "Regalo secreto")
    found = _search(carla, "secreto")
    assert found == {"lists": [], "tasks": []}


def test_skips_the_trash_and_puts_pending_tasks_first(api) -> None:
    ana = api.person("ana")
    work = _list(ana, "Trabajo")
    done = _task(ana, work, "Informe hecho", "2026-12-01")
    _task(ana, work, "Informe pendiente", "2026-12-05")
    gone = _task(ana, work, "Informe borrado")
    assert ana.patch(f"{API}/tasks/{done}", json={"status": "done"}).status_code == 200
    assert ana.delete(f"{API}/tasks/{gone}").status_code == 204

    titles = [t["title"] for t in _search(ana, "informe")["tasks"]]
    assert titles == ["Informe pendiente", "Informe hecho"]


def test_wildcards_are_searched_literally(api) -> None:
    ana = api.person("ana")
    work = _list(ana, "Trabajo")
    _task(ana, work, "Subir 100% del proyecto")
    _task(ana, work, "Subir 100 fotos")
    assert [t["title"] for t in _search(ana, "100%")["tasks"]] == ["Subir 100% del proyecto"]
    assert _search(ana, "_")["tasks"] == []


def test_needs_a_session_and_a_query_of_1_to_100_characters(api) -> None:
    ana = api.person("ana")
    assert api.anonymous().get(f"{API}/search", params={"q": "x"}).status_code == 401
    assert ana.get(f"{API}/search", params={"q": ""}).status_code == 422
    assert ana.get(f"{API}/search", params={"q": "x" * 101}).status_code == 422
    assert ana.get(f"{API}/search").status_code == 422
