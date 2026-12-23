CREATE TABLE reports (
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  what TEXT NOT NULL,
  about TEXT NOT NULL,
  log TEXT NOT NULL,
  picture TEXT,            -- how the game looked, a JPEG in base64
  before TEXT              -- how the match looked before that
);
