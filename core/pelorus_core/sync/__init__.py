"""Ship/office sync over an intermittent link.

Two chains, one owner each:

- The **ship chain** is the vessel's record. The office keeps a verbatim
  mirror of it, sequence for sequence, and checks every link and hash
  before it accepts a batch. The ship pushes what the office has not
  acknowledged yet; the office's mirror head is the acknowledgement.
- The **office chain** holds only what the office wrote (correction
  revisions, ``origin=office``). The ship pulls it, checks its links and
  hashes, and appends each office event into the ship chain under the same
  ``event_id``. The ship chain is therefore the one merged record an
  inspector reads; the office chain proves what the office sent and when.

On conflict the ship record wins: an office correction never changes the
ship's values (see ``projection.apply``), and one the ship cannot accept is
reported back with its reason instead of being forced in.

Every step is idempotent (``event_id`` is the idempotency key, the mirror
head is the push cursor), so a dropped link only means the next run picks
up where the last acknowledgement left off.
"""
