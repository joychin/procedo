-- 业务单据表 DDL（H＝host-owned）：与实例一对一
CREATE TABLE IF NOT EXISTS expense_claim (
    claim_no     TEXT PRIMARY KEY,
    instance_id  TEXT NOT NULL UNIQUE,
    applicant    TEXT NOT NULL,
    amount       NUMERIC(14, 2) NOT NULL,
    reason       TEXT NOT NULL,
    created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
