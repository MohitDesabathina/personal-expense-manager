-- Amounts are signed integer minor units. A new transaction has defect = 1,
-- which has no matching zero row. Split triggers clear that defect only when
-- the entry is balanced. The deferred FK therefore rejects bad entries at COMMIT.
CREATE TABLE IF NOT EXISTS zero (
    v INTEGER PRIMARY KEY CHECK (v = 0)
) STRICT;
INSERT OR IGNORE INTO zero(v) VALUES (0);

CREATE TABLE IF NOT EXISTS book (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    currency TEXT NOT NULL CHECK (currency IN ('USD', 'EUR', 'GBP', 'INR', 'CAD', 'AUD', 'JPY', 'KWD')),
    decimals INTEGER NOT NULL CHECK (decimals IN (0, 2, 3)),
    created_at_utc TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS account (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL CHECK (kind IN ('ASSET', 'LIABILITY', 'INCOME', 'EXPENSE', 'EQUITY')),
    name TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE,
    system INTEGER NOT NULL DEFAULT 0 CHECK (system IN (0, 1)),
    archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1))
) STRICT;

CREATE TABLE IF NOT EXISTS txn (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    on_date TEXT NOT NULL CHECK (on_date IS date(on_date)),
    payee TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL CHECK (source IN ('TYPED', 'IMPORT', 'RECURRING', 'OPENING')),
    imbalance INTEGER NOT NULL DEFAULT 0,
    split_count INTEGER NOT NULL DEFAULT 0,
    defect INTEGER NOT NULL DEFAULT 1 REFERENCES zero(v) DEFERRABLE INITIALLY DEFERRED
) STRICT;

CREATE TABLE IF NOT EXISTS split (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    txn_id INTEGER NOT NULL REFERENCES txn(id) ON DELETE CASCADE,
    account_id INTEGER NOT NULL REFERENCES account(id),
    position INTEGER NOT NULL CHECK (position BETWEEN 1 AND 100),
    memo TEXT NOT NULL DEFAULT '',
    amount INTEGER NOT NULL CHECK (amount <> 0 AND amount BETWEEN -999999999999 AND 999999999999),
    UNIQUE (txn_id, position)
) STRICT;

CREATE TABLE IF NOT EXISTS budget (
    category_id INTEGER NOT NULL REFERENCES account(id),
    from_month TEXT NOT NULL CHECK (from_month IS strftime('%Y-%m', from_month || '-01')),
    amount INTEGER CHECK (amount IS NULL OR amount BETWEEN 0 AND 999999999999),
    rollover TEXT CHECK (rollover IS NULL OR rollover IN ('NONE', 'SURPLUS', 'ALL')),
    PRIMARY KEY (category_id, from_month),
    CHECK ((amount IS NULL AND rollover IS NULL) OR (amount IS NOT NULL AND rollover IS NOT NULL))
) STRICT;

CREATE TABLE IF NOT EXISTS recurring (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE,
    unit TEXT NOT NULL CHECK (unit IN ('DAY', 'WEEK', 'MONTH', 'YEAR')),
    every INTEGER NOT NULL CHECK (every BETWEEN 1 AND 99),
    anchor TEXT NOT NULL CHECK (anchor IS date(anchor)),
    month_end INTEGER NOT NULL DEFAULT 0 CHECK (month_end IN (0, 1)),
    until TEXT CHECK (until IS NULL OR until IS date(until)),
    payee TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    ended INTEGER NOT NULL DEFAULT 0 CHECK (ended IN (0, 1))
) STRICT;

CREATE TABLE IF NOT EXISTS recurring_split (
    rule_id INTEGER NOT NULL REFERENCES recurring(id) ON DELETE CASCADE,
    position INTEGER NOT NULL CHECK (position BETWEEN 1 AND 100),
    account_id INTEGER NOT NULL REFERENCES account(id),
    memo TEXT NOT NULL DEFAULT '',
    amount INTEGER NOT NULL CHECK (amount <> 0 AND amount BETWEEN -999999999999 AND 999999999999),
    PRIMARY KEY (rule_id, position)
) STRICT;

CREATE TABLE IF NOT EXISTS recurring_done (
    rule_id INTEGER NOT NULL REFERENCES recurring(id),
    k INTEGER NOT NULL CHECK (k >= 0),
    due_on TEXT NOT NULL CHECK (due_on IS date(due_on)),
    state TEXT NOT NULL CHECK (state IN ('POSTED', 'SKIPPED')),
    txn_id INTEGER REFERENCES txn(id) ON DELETE SET NULL,
    PRIMARY KEY (rule_id, k)
) STRICT;

CREATE TABLE IF NOT EXISTS import_profile (
    account_id INTEGER PRIMARY KEY REFERENCES account(id),
    delimiter TEXT NOT NULL CHECK (length(delimiter) = 1),
    encoding TEXT NOT NULL CHECK (encoding IN ('utf-8-sig', 'utf-8', 'cp1252')),
    date_column INTEGER NOT NULL CHECK (date_column >= 0),
    amount_column INTEGER NOT NULL CHECK (amount_column >= 0),
    text_column INTEGER NOT NULL CHECK (text_column >= 0),
    reference_column INTEGER CHECK (reference_column IS NULL OR reference_column >= 0),
    date_format TEXT NOT NULL,
    decimal_mark TEXT NOT NULL CHECK (decimal_mark IN ('.', ',')),
    sign_rule TEXT NOT NULL CHECK (sign_rule IN ('AS_SIGNED', 'REVERSED')),
    has_header INTEGER NOT NULL DEFAULT 0 CHECK (has_header IN (0, 1))
) STRICT;

CREATE TABLE IF NOT EXISTS import_file (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES account(id),
    file_name TEXT NOT NULL,
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
    imported_at_utc TEXT NOT NULL,
    rows_added INTEGER NOT NULL CHECK (rows_added >= 0)
) STRICT;

CREATE TABLE IF NOT EXISTS import_row (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES account(id),
    key TEXT NOT NULL,
    identity_key TEXT NOT NULL,
    payload_sha256 TEXT NOT NULL,
    first_file_id INTEGER NOT NULL REFERENCES import_file(id),
    first_line_no INTEGER NOT NULL CHECK (first_line_no > 0),
    bank_date TEXT NOT NULL CHECK (bank_date IS date(bank_date)),
    bank_amount INTEGER NOT NULL CHECK (bank_amount <> 0),
    bank_text TEXT NOT NULL,
    disposition TEXT NOT NULL CHECK (disposition IN ('UNDECIDED', 'LINKED', 'LEFT_OUT')),
    UNIQUE (account_id, key)
) STRICT;

CREATE TABLE IF NOT EXISTS import_link (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    import_row_id INTEGER NOT NULL REFERENCES import_row(id),
    txn_id INTEGER REFERENCES txn(id) ON DELETE SET NULL
) STRICT;

CREATE INDEX IF NOT EXISTS import_row_identity ON import_row(account_id, identity_key);
CREATE INDEX IF NOT EXISTS import_link_row ON import_link(import_row_id);
CREATE INDEX IF NOT EXISTS import_link_txn ON import_link(txn_id);

CREATE TRIGGER IF NOT EXISTS split_after_insert
AFTER INSERT ON split
BEGIN
    UPDATE txn
       SET imbalance = imbalance + NEW.amount,
           split_count = split_count + 1,
           defect = CASE
               WHEN imbalance + NEW.amount = 0 AND split_count + 1 >= 2 THEN 0
               ELSE 1
           END
     WHERE id = NEW.txn_id;
END;

CREATE TRIGGER IF NOT EXISTS split_after_delete
AFTER DELETE ON split
BEGIN
    UPDATE txn
       SET imbalance = imbalance - OLD.amount,
           split_count = split_count - 1,
           defect = CASE
               WHEN imbalance - OLD.amount = 0 AND split_count - 1 >= 2 THEN 0
               ELSE 1
           END
     WHERE id = OLD.txn_id;
END;

CREATE TRIGGER IF NOT EXISTS split_move_refused
BEFORE UPDATE OF txn_id ON split
WHEN NEW.txn_id <> OLD.txn_id
BEGIN
    SELECT RAISE(ABORT, 'A split cannot move to another transaction');
END;

CREATE TRIGGER IF NOT EXISTS split_after_amount_update
AFTER UPDATE OF amount ON split
BEGIN
    UPDATE txn
       SET imbalance = imbalance - OLD.amount + NEW.amount,
           defect = CASE
               WHEN imbalance - OLD.amount + NEW.amount = 0 AND split_count >= 2 THEN 0
               ELSE 1
           END
     WHERE id = NEW.txn_id;
END;

PRAGMA application_id = 1346719025;
PRAGMA user_version = 1;
