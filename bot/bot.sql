CREATE TABLE links (
  key TEXT PRIMARY KEY,         -- a hash of the key that the app has: from this nobody gets the key
  at INTEGER NOT NULL,          -- when something came from that app last, in seconds
  code TEXT UNIQUE,             -- what has to be typed on Discord, until somebody has done so
  person TEXT,                  -- who did, the number that Discord has for them
  channel TEXT,                 -- where it posts
  state TEXT                    -- how each account was doing last, as JSON, for /status
);
CREATE INDEX people ON links (person);
