"""Unit tests for dedup identity key normalization."""
import hashlib

from app.services.dedup import identity_key


def test_email_normalized():
    a = identity_key("  Ada@Example.COM ", None)
    b = identity_key("ada@example.com", None)
    assert a == b == hashlib.sha256(b"ada@example.com").hexdigest()


def test_linkedin_url_normalized():
    a = identity_key(None, "https://linkedin.com/in/ADA/")
    b = identity_key(None, "https://linkedin.com/in/ada")
    assert a == b


def test_email_takes_precedence_over_linkedin():
    with_email = identity_key("ada@example.com", "https://linkedin.com/in/ada")
    email_only = identity_key("ada@example.com", None)
    assert with_email == email_only


def test_distinct_identities_distinct_keys():
    assert identity_key("a@x.com", None) != identity_key("b@x.com", None)
