import mongomock
import pymongo
import pytest

from cse_chunk.cli import main
from cse_chunk.config import MongoSettings
from cse_chunk.store import StoreError, chunk_files, connect, store_all
from test_runner import REPORT, setup


@pytest.fixture
def collection():
    return connect(MongoSettings(), mongomock.MongoClient())


def chunked(tmp_path, *args):
    config, out = setup(tmp_path)
    assert main(["run", "--config", str(config), *args]) == 0
    return config, out


def test_chunk_files_are_found_by_strategy(tmp_path):
    _, out = chunked(tmp_path, "--strategy", "all")
    found = chunk_files(out, ["structure_aware", "fixed_size"])
    assert [(r, s) for r, s, _ in found] == [(REPORT, "fixed_size"), (REPORT, "structure_aware")]


def test_chunks_are_stored_and_can_be_queried_by_company_year_and_section(tmp_path, collection):
    _, out = chunked(tmp_path)
    counts = store_all(collection, out, ["structure_aware"])
    assert counts["reports"] == 1 and counts["chunks"] == collection.count_documents({})
    query = {"company": "NATIONS TRUST BANK PLC", "year": 2024, "strategy": "structure_aware",
             "section": "profit_or_loss"}
    [doc] = list(collection.find(query))
    assert doc["_id"].startswith(f"{REPORT}#structure_aware#") and doc["type"] == "table"


def test_storing_again_replaces_instead_of_duplicating(tmp_path, collection):
    config, out = chunked(tmp_path)
    store_all(collection, out, ["structure_aware"])
    first = collection.count_documents({})
    collection.insert_one({"_id": "stale", "report_id": REPORT, "strategy": "structure_aware", "index": 999})
    store_all(collection, out, ["structure_aware"])
    assert collection.count_documents({}) == first
    assert collection.find_one({"_id": "stale"}) is None


def test_strategies_are_stored_side_by_side(tmp_path, collection):
    _, out = chunked(tmp_path, "--strategy", "all")
    store_all(collection, out, ["structure_aware", "fixed_size", "whole_document"])
    assert set(collection.distinct("strategy")) == {"structure_aware", "fixed_size", "whole_document"}
    assert collection.count_documents({"strategy": "whole_document"}) == 1


def test_indexes_are_created(collection):
    names = set(collection.index_information())
    assert {"report_strategy_index", "company_year_strategy_section"} <= names


def test_a_missing_connection_string_is_explained(monkeypatch):
    monkeypatch.delenv("MONGODB_URI", raising=False)
    with pytest.raises(StoreError, match="MONGODB_URI"):
        connect(MongoSettings())


def test_cli_store(tmp_path, monkeypatch, capsys):
    config, _ = chunked(tmp_path)
    client = mongomock.MongoClient()
    monkeypatch.setattr(pymongo, "MongoClient", lambda *args, **kwargs: client)
    monkeypatch.setenv("MONGODB_URI", "mongodb://example")
    assert main(["store", "--config", str(config)]) == 0
    assert "Stored" in capsys.readouterr().out
    assert client["chunkwise_cse"]["chunks"].count_documents({"report_id": REPORT}) > 0


def test_cli_store_without_connection_string(tmp_path, monkeypatch, capsys):
    config, _ = chunked(tmp_path)
    monkeypatch.delenv("MONGODB_URI", raising=False)
    assert main(["store", "--config", str(config)]) == 2
    assert "MONGODB_URI" in capsys.readouterr().err
