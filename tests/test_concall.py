import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from engine import concall, store


def make_pdf(path, pages):
    w = PdfWriter()
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    for text in pages:
        p = w.add_blank_page(width=300, height=300)
        s = DecodedStreamObject()
        s.set_data(f"BT /F1 12 Tf 20 150 Td ({text}) Tj ET".encode())
        p[NameObject("/Contents")] = w._add_object(s)
        p[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    with open(path, "wb") as f:
        w.write(f)
    return path


def summary(**kw):
    s = {"verdict": "Steady", "guidance": {"revenue": "kept", "margin": "raised", "capex": "not_given"},
         "demand_outlook": "stable", "risks": ["currency"],
         "hard_questions": [{"q": "Margins?", "answer_quality": "clear"}],
         "tone_change": "same", "quotes": [{"text": "We expect steady demand", "page": 2}]}
    s.update(kw)
    return s


def test_save_and_extract_text_pages(tmp_path):
    pdf = make_pdf(tmp_path / "t.pdf", ["Hello page one", "Second page text"])
    meta = concall.save_transcript("tcs", "https://x.example/t.pdf", pdf, quarter="2026-Q3", date="2026-10-10")
    assert meta["symbol"] == "TCS" and meta["quarter"] == "2026-Q3" and meta["url"] == "https://x.example/t.pdf"
    pages = concall.extract_text(meta["path"])
    assert [p["page"] for p in pages] == [1, 2]
    assert "Hello page one" in pages[0]["text"] and "Second page" in pages[1]["text"]
    assert store.read_json("transcripts/TCS/2026-Q3/meta.json")["date"] == "2026-10-10"


def test_save_text_transcript(tmp_path):
    meta = concall.save_transcript("TCS", "u", "Plain text call", quarter="2026-Q3", date="2026-10-10")
    assert concall.extract_text(meta["path"]) == [{"page": 1, "text": "Plain text call"}]


def test_previous_summary_loaded():
    concall.save_summary("TCS", "2026-Q2", summary(verdict="Confident"))
    concall.save_summary("TCS", "2026-Q3", summary())
    prev = concall.previous("TCS", "2026-Q3")
    assert prev["verdict"] == "Confident" and prev["quarter"] == "2026-Q2"


def test_summary_validation_rejects_long_quote():
    with pytest.raises(ValueError):
        concall.save_summary("TCS", "2026-Q3", summary(quotes=[{"text": "word " * 26, "page": 1}]))


def test_summary_validation_rejects_bad_verdict():
    with pytest.raises(ValueError):
        concall.save_summary("TCS", "2026-Q3", summary(verdict="Great"))
    with pytest.raises(ValueError):
        concall.save_summary("TCS", "2026-Q3", summary(guidance={"revenue": "up", "margin": "kept", "capex": "cut"}))


def test_no_transcript_previous_none():
    assert concall.previous("INFY", "2026-Q3") is None
    concall.save_summary("INFY", "2026-Q3", summary())
    assert concall.previous("INFY", "2026-Q3") is None


def test_cli_roundtrip(tmp_path, capsys):
    import json
    from engine import cli
    f = tmp_path / "t.txt"
    f.write_text("Management said demand is steady.")
    cli.main(["concall-save", "--symbol", "TCS", "--url", "u", "--file", str(f), "--quarter", "2026-Q3"])
    cli.main(["concall-text", "--symbol", "TCS", "--quarter", "2026-Q3"])
    out = capsys.readouterr().out.strip().splitlines()
    assert json.loads(out[-1])["data"]["pages"][0]["text"].startswith("Management")
    s = tmp_path / "s.json"
    s.write_text(json.dumps(summary()))
    cli.main(["concall-summary-save", "--symbol", "TCS", "--quarter", "2026-Q3", "--file", str(s)])
    cli.main(["concall-previous", "--symbol", "TCS", "--quarter", "2026-Q4"])
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["data"]["previous"]["verdict"] == "Steady"
