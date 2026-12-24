"""Offline unit tests for the NCBI BLASTn lookup adapter."""

from dataclasses import dataclass

import pytest

from biomind.bioinformatics.alignment import NcbiBlastAdapter, parse_blast_xml
from biomind.bioinformatics.errors import (
    ExternalServiceError,
    ExternalServiceTimeoutError,
)
from biomind.bioinformatics.sequence import SequenceValidationError


@dataclass
class _FakeResponse:
    text: str = ""
    content: bytes = b""
    status_code: int = 200


_MATCH_XML = b"""<?xml version="1.0"?>
<BlastOutput>
  <BlastOutput_version>BLASTN 2.15.0+</BlastOutput_version>
  <BlastOutput_iterations>
    <Iteration>
      <Iteration_hits>
        <Hit>
          <Hit_accession>NM_000546</Hit_accession>
          <Hit_def>Homo sapiens tumor protein p53 (TP53), mRNA</Hit_def>
          <Hit_hsps>
            <Hsp>
              <Hsp_bit-score>185.0</Hsp_bit-score>
              <Hsp_evalue>1e-45</Hsp_evalue>
              <Hsp_query-from>1</Hsp_query-from>
              <Hsp_query-to>100</Hsp_query-to>
              <Hsp_hit-from>10</Hsp_hit-from>
              <Hsp_hit-to>109</Hsp_hit-to>
              <Hsp_hit-frame>1</Hsp_hit-frame>
              <Hsp_identity>99</Hsp_identity>
              <Hsp_align-len>100</Hsp_align-len>
            </Hsp>
          </Hit_hsps>
        </Hit>
      </Iteration_hits>
    </Iteration>
  </BlastOutput_iterations>
</BlastOutput>
"""

_WEAK_XML = b"""<?xml version="1.0"?>
<BlastOutput>
  <BlastOutput_version>BLASTN 2.15.0+</BlastOutput_version>
  <BlastOutput_iterations>
    <Iteration>
      <Iteration_hits>
        <Hit>
          <Hit_accession>XM_0001</Hit_accession>
          <Hit_def>Weak partial match</Hit_def>
          <Hit_hsps>
            <Hsp>
              <Hsp_bit-score>40.0</Hsp_bit-score>
              <Hsp_evalue>0.1</Hsp_evalue>
              <Hsp_query-from>1</Hsp_query-from>
              <Hsp_query-to>25</Hsp_query-to>
              <Hsp_hit-from>1</Hsp_hit-from>
              <Hsp_hit-to>25</Hsp_hit-to>
              <Hsp_hit-frame>1</Hsp_hit-frame>
              <Hsp_identity>20</Hsp_identity>
              <Hsp_align-len>25</Hsp_align-len>
            </Hsp>
          </Hit_hsps>
        </Hit>
      </Iteration_hits>
    </Iteration>
  </BlastOutput_iterations>
</BlastOutput>
"""

_EMPTY_XML = b"""<?xml version="1.0"?><BlastOutput><BlastOutput_version>BLASTN 2.15.0+</BlastOutput_version></BlastOutput>"""


def test_parse_blast_xml_confident_weak_and_empty() -> None:
    matched = parse_blast_xml(_MATCH_XML, database="nt", query_length=100, request_id="RID123")
    assert matched.status == "matched"
    assert matched.top_confident_hit is not None
    assert matched.top_confident_hit.accession == "NM_000546"
    assert matched.top_confident_hit.identity_pct == 99.0
    assert matched.top_confident_hit.coverage_pct == 100.0
    assert matched.top_confident_hit.strand == "+"
    assert matched.database_version == "BLASTN 2.15.0+"

    weak = parse_blast_xml(_WEAK_XML, database="nt", query_length=100)
    assert weak.status == "no_confident_match"
    assert weak.top_confident_hit is None
    assert len(weak.hits) == 1

    empty = parse_blast_xml(_EMPTY_XML, database="nt", query_length=100)
    assert empty.status == "no_hits"
    assert empty.top_confident_hit is None


def test_blast_adapter_submits_polls_and_retries() -> None:
    post_calls = 0
    get_calls = 0

    def fake_post(url, timeout, data):
        nonlocal post_calls
        post_calls += 1
        if post_calls == 1:
            return _FakeResponse(status_code=503, text="busy")
        return _FakeResponse(text="<!--\nRID = ABC987\n-->")

    def fake_get(url, timeout, params):
        nonlocal get_calls
        get_calls += 1
        if params.get("FORMAT_OBJECT") == "SearchInfo":
            state = "WAITING" if get_calls == 1 else "READY"
            return _FakeResponse(text=f"Status={state}")
        return _FakeResponse(content=_MATCH_XML)

    adapter = NcbiBlastAdapter(
        database="nt",
        max_retries=2,
        max_polls=3,
        http_post=fake_post,
        http_get=fake_get,
        sleep_fn=lambda _: None,
    )
    result = adapter.search_sequence("A" * 100)
    assert post_calls == 2
    assert result.status == "matched"
    assert result.request_id == "ABC987"


def test_blast_adapter_separates_bad_input_from_timeout() -> None:
    def always_timeout(url, timeout, data):
        raise TimeoutError("timed out")

    adapter = NcbiBlastAdapter(
        database="nt",
        max_retries=1,
        http_post=always_timeout,
        sleep_fn=lambda _: None,
    )

    with pytest.raises(SequenceValidationError):
        adapter.search_sequence("BAD123")

    with pytest.raises(ExternalServiceTimeoutError):
        adapter.search_sequence("ACGT" * 10)


def test_blast_malformed_xml_raises_external_error() -> None:
    with pytest.raises(ExternalServiceError, match="Malformed XML"):
        parse_blast_xml(b"<broken", database="nt", query_length=10)
