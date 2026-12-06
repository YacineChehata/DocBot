from app.sanitizer import is_sensitive_file, sanitize


def test_redacts_api_keys_and_tokens():
    text = 'OPENAI = "sk-proj-abcdefghijklmnopqrstuvwxyz123456"\ngh = ghp_abcdefghijklmnopqrstuvwxyz0123456789'
    r = sanitize(text)
    assert "sk-proj-abcdef" not in r.text
    assert "ghp_abcdef" not in r.text
    assert r.total >= 2


def test_redacts_password_assignments():
    r = sanitize('db_password = "SuperSecret123"\nconfig = {"apiKey": "abcd1234efgh"}')
    assert "SuperSecret123" not in r.text
    assert "abcd1234efgh" not in r.text
    assert r.text.count("[REDACTED_SECRET]") == 2


def test_keeps_environment_variable_references():
    code = 'api_key = "${API_KEY}"\npassword = "changeme"'
    assert sanitize(code).text == code


def test_redacts_personal_data():
    r = sanitize("contact: jean.dupont@gmail.com, tel +216 22 123 456, serveur 192.168.1.20")
    assert "jean.dupont" not in r.text
    assert "22 123 456" not in r.text
    assert "192.168.1.20" not in r.text
    assert {"EMAIL", "PHONE", "IP"} <= set(r.counts)


def test_redacts_password_in_database_url():
    r = sanitize("DATABASE_URL=postgres://admin:motdepasse@db:5432/app")
    assert "motdepasse" not in r.text
    assert "postgres://admin:[REDACTED_PASSWORD]@db" in r.text


def test_does_not_alter_normal_code():
    code = "def area(r):\n    return 3.14159 * r ** 2\n\nversion = '1.2.3'\nfor i in range(10, 20):\n    pass\n"
    assert sanitize(code).text == code


def test_sensitive_files_detected():
    assert is_sensitive_file(".env")
    assert is_sensitive_file("config/.env.production")
    assert is_sensitive_file("keys/server.pem")
    assert not is_sensitive_file("src/environment.py")
