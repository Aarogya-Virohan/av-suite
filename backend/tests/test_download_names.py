"""N2 (30 Nov 2026): every generated PDF is named "<Patient Name> (<document number>).pdf"."""

from __future__ import annotations

import re
from urllib.parse import unquote

import pytest

from app.services.download_names import clean_part, document_disposition, document_filename


def test_name_and_number_in_brackets():
    assert document_filename("Priya Sharma", "INV-2627-000012") == "Priya Sharma (INV-2627-000012).pdf"
    assert document_filename("Priya Sharma", "RCP-2627-000031") == "Priya Sharma (RCP-2627-000031).pdf"
    assert document_filename("Priya Sharma", "ASC-RX-000007") == "Priya Sharma (ASC-RX-000007).pdf"
    assert document_filename("Priya Sharma", "ASC-POS-000004") == "Priya Sharma (ASC-POS-000004).pdf"
    assert document_filename("Priya Sharma", "ASC-PSY-000002") == "Priya Sharma (ASC-PSY-000002).pdf"


@pytest.mark.parametrize("bad", list('\\/:*?"<>|') + ["\x00", "\n", "\t", "\x7f"])
def test_illegal_characters_never_reach_the_file_name(bad):
    name = document_filename(f"A{bad}B", f"X{bad}Y")
    assert bad not in name.replace(" ", "") or bad in " "
    assert not re.search(r'[\\/:*?"<>|\x00-\x1f\x7f]', name)


def test_traversal_and_dots_are_harmless():
    name = document_filename("../../etc/passwd", "..")
    assert "/" not in name and ".." not in name.replace(").pdf", "")
    assert document_filename("  ...  ", "n") == "Patient (n).pdf"
    assert document_filename("", "") == "Patient (document).pdf"
    assert document_filename(None, None) == "Patient (document).pdf"


def test_spaces_are_collapsed_and_length_capped():
    assert document_filename("  Priya    Sharma ", "INV-1") == "Priya Sharma (INV-1).pdf"
    assert len(clean_part("A" * 500, limit=80)) == 80
    assert len(document_filename("A" * 500, "N" * 500)) < 140


def test_ascii_name_has_no_extended_filename():
    value = document_disposition("Priya Sharma", "INV-2627-000012")
    assert value == 'attachment; filename="Priya Sharma (INV-2627-000012).pdf"'


def test_non_ascii_name_gets_rfc5987_and_a_safe_ascii_fallback():
    value = document_disposition("प्रिया शर्मा", "ASC-RX-000007")
    assert 'filename="Patient (ASC-RX-000007).pdf"' in value
    star = re.search(r"filename\*=UTF-8''([^;]+)$", value)
    assert star and unquote(star.group(1)) == "प्रिया शर्मा (ASC-RX-000007).pdf"
    value = document_disposition("José Núñez", "RCP-1")
    assert 'filename="Jose Nunez (RCP-1).pdf"' in value
    assert unquote(re.search(r"filename\*=UTF-8''([^;]+)$", value).group(1)) == "José Núñez (RCP-1).pdf"
    # The header value itself is plain ASCII, so any server / proxy accepts it.
    value.encode("ascii")


def test_header_cannot_be_split_by_a_name():
    value = document_disposition('Evil"; filename="x\r\nSet-Cookie: a=b', "N")
    assert "\r" not in value and "\n" not in value
    assert value.count('filename="') == 1
