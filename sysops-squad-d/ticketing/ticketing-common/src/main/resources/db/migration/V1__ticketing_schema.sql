-- Ticketing domain schema (ticketing-db). Owned by the three Ticketing services;
-- each of them runs this migration on boot, and Flyway's advisory lock makes that safe.

CREATE TABLE IF NOT EXISTS experts (
    id          VARCHAR(32)  PRIMARY KEY,
    name        VARCHAR(120) NOT NULL,
    email       VARCHAR(200) NOT NULL,
    location    VARCHAR(120) NOT NULL,
    status      VARCHAR(20)  NOT NULL,
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS tickets (
    ticket_key      VARCHAR(32)  PRIMARY KEY,
    customer_id     VARCHAR(32)  NOT NULL,
    customer_name   VARCHAR(120),
    customer_email  VARCHAR(200),
    description     TEXT         NOT NULL,
    location        VARCHAR(120),
    status          VARCHAR(20)  NOT NULL,
    expert_id       VARCHAR(32),
    received_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    assigned_at     TIMESTAMPTZ,
    completed_at    TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS tickets_status_idx ON tickets (status);
CREATE INDEX IF NOT EXISTS experts_status_location_idx ON experts (status, location);

CREATE TABLE IF NOT EXISTS notifications (
    id          BIGSERIAL    PRIMARY KEY,
    ticket_key  VARCHAR(32)  NOT NULL,
    kind        VARCHAR(40)  NOT NULL,
    recipient   VARCHAR(200) NOT NULL,
    subject     VARCHAR(300) NOT NULL,
    body        TEXT         NOT NULL,
    sent_at     TIMESTAMPTZ  NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS notifications_ticket_key_idx ON notifications (ticket_key);
