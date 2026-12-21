"""Property-based API fuzzing from the committed OpenAPI spec (Schemathesis).

Every generated request, valid or not, must get a documented status code and a body that
matches the documented schema; nothing may end in a 500.
"""
import shutil

import pytest
import schemathesis
from hypothesis import HealthCheck, settings
from schemathesis.specs.openapi.checks import positive_data_acceptance

from app.main import app

schema = schemathesis.openapi.from_asgi("/openapi.json", app)


# Without Tesseract the service answers 503 by design, which a fuzzer reports as a server error.
@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract not installed")
@schema.parametrize()
@settings(max_examples=60, deadline=None, suppress_health_check=list(HealthCheck))
def test_api_conforms_to_spec(case):
    # Schema-valid is not the same as acceptable here: random bytes that fit the schema are
    # still not a document image, so a 400/422 is the correct answer. All other checks
    # (no 5xx, documented status codes, response schema, headers, rejecting invalid
    # input) stay on.
    case.call_and_validate(excluded_checks=[positive_data_acceptance])
