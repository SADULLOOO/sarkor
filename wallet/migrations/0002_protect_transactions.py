from django.db import migrations

PROTECT = """
CREATE FUNCTION wallet_transaction_is_final() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'Transactions can not be changed or deleted';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER wallet_transaction_is_final
BEFORE UPDATE OR DELETE ON wallet_transaction
FOR EACH ROW EXECUTE FUNCTION wallet_transaction_is_final();
"""

UNPROTECT = """
DROP TRIGGER wallet_transaction_is_final ON wallet_transaction;
DROP FUNCTION wallet_transaction_is_final();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("wallet", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(PROTECT, UNPROTECT),
    ]
