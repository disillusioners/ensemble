"""Unit tests for the mechanical df summary script."""

import importlib.util
import os
import sys
from pathlib import Path

MOD_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "maintenance", "evidence_df_summary.py")
)
spec = importlib.util.spec_from_file_location("evidence_df_summary", MOD_PATH)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

EVIDENCE = """===== READ-ONLY LEG 5: df BEFORE =====
Filesystem        1B-blocks         Used  Available Use% Mounted on
/dev/sda1      246918062080 241701019648 5200265216  98% /
Filesystem        1B-blocks         Used  Available Use% Mounted on
/dev/sda1      246918062080 241701019648 5200265216  98% /

--- df AFTER /home/nea ---
Filesystem        1B-blocks         Used  Available Use% Mounted on
/dev/sda1      246918062080 238561632256 8339652608  97% /
--- df AFTER / ---
Filesystem        1B-blocks         Used  Available Use% Mounted on
/dev/sda1      246918062080 238561632256 8339652608  97% /
"""


def test_df_summary_real_numbers(capsys, tmp_path):
    p = tmp_path / "evidence.txt"
    p.write_text(EVIDENCE, encoding="utf-8")
    code = mod.main([str(p)])
    assert code == 0
    out = capsys.readouterr().out
    lines = out.splitlines()
    assert lines[0] == "SUMMARY"
    assert "before: used=241701019648 available=5200265216 total=246918062080 use_pct_reported=98" in out
    assert "after:  used=238561632256 available=8339652608 total=246918062080 use_pct_reported=97" in out
    assert "used_delta_bytes=3139387392" in out
    assert "available_delta_bytes=3139387392" in out
    assert "deltas_agree=true" in out
    assert "before_used_ratio=0.978871" in out
    # ratio is NOT the ceiling percentage (0.98)
    assert "before_used_ratio=0.98" not in out
    assert "before_used_ratio=0.980000" not in out


def test_refusal_missing_before(capsys, tmp_path):
    text = EVIDENCE.replace("===== READ-ONLY LEG 5: df BEFORE =====", "===== READ-ONLY LEG 5: df (no before marker) =====")
    # remove before header entirely
    text = text.replace("===== READ-ONLY LEG 5: df (no before marker) =====", "")
    p = tmp_path / "evidence.txt"
    p.write_text(text, encoding="utf-8")
    code = mod.main([str(p)])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "BEFORE" in captured.err or "before" in captured.err.lower()


def test_refusal_missing_after(capsys, tmp_path):
    # remove all after headers
    text = EVIDENCE.replace("--- df AFTER /home/nea ---", "").replace("--- df AFTER / ---", "")
    p = tmp_path / "evidence.txt"
    p.write_text(text, encoding="utf-8")
    code = mod.main([str(p)])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert "AFTER" in captured.err or "after" in captured.err.lower()


def test_refusal_unparseable(capsys, tmp_path):
    # before block with no '/' row
    text = """===== READ-ONLY LEG 5: df BEFORE =====
Filesystem        1B-blocks         Used  Available Use% Mounted on
/dev/sda1      246918062080 241701019648 5200265216  98% /home

--- df AFTER / ---
Filesystem        1B-blocks         Used  Available Use% Mounted on
/dev/sda1      246918062080 238561632256 8339652608  97% /
"""
    p = tmp_path / "evidence.txt"
    p.write_text(text, encoding="utf-8")
    code = mod.main([str(p)])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""


def test_no_args(capsys):
    code = mod.main([])
    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
