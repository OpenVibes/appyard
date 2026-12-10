from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from appyard.apk import BadApk
from appyard.auth import Auth
from appyard.db import DB, Conflict, NotFound
from appyard.store import Store

from .conftest import FIXTURES

KEYS = dict(line.split() for line in (FIXTURES / "keys.txt").read_text().splitlines())
ALPHA, BETA = "com.example.alpha", "com.example.beta"


@pytest.fixture
def store(tmp_path: Path) -> Store:
    db = DB(tmp_path / "appyard.sqlite")
    return Store(db, tmp_path, max_apk_mb=300)


@pytest.fixture
def people(store):
    a = Auth(store.db, registration="open")
    owner = a.register("owner@example.com", "long password one")
    member = a.register("member@example.com", "long password two")
    return owner, member


def put(store: Store, name: str, **kw) -> dict:
    """Copies a fixture into incoming/, as an upload would, and ingests it."""
    src = store.incoming / name
    shutil.copy(FIXTURES / name, src)
    return store.ingest(src, user_id="u1", via="test", **kw)


def test_ingest_new_app(store, people):
    owner, _ = people
    v = put(store, "alpha-1.apk", notes="First")
    assert (v["package"], v["code"], v["name"], v["existing"]) == (ALPHA, 1, "1.0", False)
    assert store.apk_path(ALPHA, 1).read_bytes() == (FIXTURES / "alpha-1.apk").read_bytes()
    app = store.app_for(owner, ALPHA)
    assert app["label"] == "Alpha Notes"
    assert app["latest"]["code"] == 1
    assert app["icon_sha"] and (store.icons_dir / f"{app['icon_sha']}.png").exists()
    assert list(store.incoming.iterdir()) == []


def test_newer_version_becomes_latest(store, people):
    owner, _ = people
    put(store, "alpha-1.apk")
    put(store, "alpha-2.apk")
    assert store.app_for(owner, ALPHA)["latest"]["code"] == 2
    assert [v["code"] for v in store.versions(owner, ALPHA)] == [2, 1]


def test_same_file_again_is_not_an_error(store, people):
    put(store, "alpha-1.apk")
    put(store, "alpha-2.apk")
    again = put(store, "alpha-2.apk")
    assert again["existing"] is True and again["code"] == 2


def test_different_file_with_the_same_version_code_is_refused(store, people):
    owner, _ = people
    put(store, "alpha-2.apk")
    with pytest.raises(Conflict):
        put(store, "alpha-2-other.apk")
    assert store.app_for(owner, ALPHA)["latest"]["sha256"] != ""
    assert len(store.versions(owner, ALPHA)) == 1
    assert list(store.incoming.iterdir()) == []


def test_other_signer_is_refused_naming_both_keys(store, people):
    owner, _ = people
    put(store, "alpha-1.apk")
    with pytest.raises(Conflict) as e:
        put(store, "alpha-3-keyB.apk")
    assert KEYS["A"][:16] in str(e.value) and KEYS["B"][:16] in str(e.value)
    assert store.app_for(owner, ALPHA)["latest"]["code"] == 1


def test_force_signer_accepts_and_resets_the_signer(store, people):
    owner, _ = people
    put(store, "alpha-1.apk")
    v = put(store, "alpha-3-keyB.apk", force_signer=True)
    assert v["code"] == 3
    app = store.app_for(owner, ALPHA)
    assert app["signer"] == KEYS["B"]
    assert "signer.reset" in [a["action"] for a in store.activity()]


def test_bad_file_is_refused_and_cleaned_up(store):
    cut = store.incoming / "cut.apk"
    cut.write_bytes((FIXTURES / "alpha-1.apk").read_bytes()[:4000])
    with pytest.raises(BadApk):
        store.ingest(cut, user_id="u1", via="test")
    assert list(store.incoming.iterdir()) == []
    assert store.db.val("SELECT COUNT(*) FROM apps", default=0) == 0


def test_hidden_app_looks_missing_to_a_member(store, people):
    owner, member = people
    put(store, "alpha-1.apk")
    put(store, "alpha-2.apk")
    store.set_access(ALPHA, "admins", [])
    assert store.app_for(owner, ALPHA)["package"] == ALPHA
    with pytest.raises(NotFound):
        store.app_for(member, ALPHA)
    assert store.apps_for(member) == []
    assert store.updates(member, {ALPHA: 1}, include_beta=False) == []
    store.set_access(ALPHA, "chosen", [member["id"]])
    assert store.app_for(member, ALPHA)["package"] == ALPHA


def test_yanked_version_is_not_offered(store, people):
    owner, _ = people
    put(store, "alpha-1.apk")
    put(store, "alpha-2.apk")
    store.yank(ALPHA, 2, True)
    assert store.updates(owner, {ALPHA: 1}, include_beta=False) == []
    assert store.app_for(owner, ALPHA)["latest"]["code"] == 1
    store.yank(ALPHA, 2, False)
    assert [u["version"]["code"] for u in store.updates(owner, {ALPHA: 1}, include_beta=False)] == [2]


def test_beta_only_offered_when_asked(store, people):
    owner, _ = people
    put(store, "alpha-1.apk")
    put(store, "alpha-2.apk", channel="beta")
    assert store.app_for(owner, ALPHA)["latest"]["code"] == 1
    assert store.app_for(owner, ALPHA)["latest_beta"]["code"] == 2
    assert store.updates(owner, {ALPHA: 1}, include_beta=False) == []
    assert [u["version"]["code"] for u in store.updates(owner, {ALPHA: 1}, include_beta=True)] == [2]


def test_delete_version_can_be_undone(store, people):
    owner, _ = people
    put(store, "alpha-1.apk")
    put(store, "alpha-2.apk")
    path = store.apk_path(ALPHA, 2)
    activity_id = store.delete_version(ALPHA, 2)
    assert [v["code"] for v in store.versions(owner, ALPHA)] == [1]
    assert not path.exists()
    store.undo(activity_id)
    assert [v["code"] for v in store.versions(owner, ALPHA)] == [2, 1]
    assert store.apk_path(ALPHA, 2).exists()


def test_new_version_refreshes_the_icon_and_keeps_it_when_undrawable(store, people):
    owner, _ = people
    put(store, "alpha-1.apk")
    sha = store.app_for(owner, ALPHA)["icon_sha"]
    store.render_icon = lambda info: None
    put(store, "alpha-2.apk")
    assert store.app_for(owner, ALPHA)["icon_sha"] == sha


def test_storage_adds_up(store, people):
    put(store, "alpha-1.apk")
    put(store, "beta-1.apk")
    s = store.storage()
    assert s["apks"] == sum((FIXTURES / n).stat().st_size for n in ("alpha-1.apk", "beta-1.apk"))
    assert {a["package"] for a in s["apps"]} == {ALPHA, BETA}


def test_publishing_an_older_version_keeps_the_newer_icon(store, people):
    from appyard.icons import letter_tile

    owner, _ = people
    put(store, "alpha-2.apk")
    icon = store.app_for(owner, ALPHA)["icon_sha"]
    store.render_icon = lambda info: letter_tile("Z")
    put(store, "alpha-1.apk")
    assert store.app_for(owner, ALPHA)["icon_sha"] == icon
    put(store, "alpha-3.apk")
    assert store.app_for(owner, ALPHA)["icon_sha"] != icon
