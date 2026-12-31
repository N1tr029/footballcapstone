"""Per-play checkpoints within one immutable local upload job.

Only the inference worker claims plays. User actions can prioritize an
unclaimed play between claims without touching the one on the device.
"""
import json


class PlayQueue:
    def __init__(self, queue, ticket):
        self.queue, self.ticket = queue, ticket

    @staticmethod
    def create(db):
        db.execute("""CREATE TABLE IF NOT EXISTS play_jobs (
            ticket TEXT, ordinal INTEGER, clip TEXT, start INTEGER, stop INTEGER, fps REAL,
            state TEXT, priority INTEGER DEFAULT 0, result TEXT,
            PRIMARY KEY(ticket, ordinal), UNIQUE(ticket, clip))""")

    def initialize(self, windows, first=1):
        with self.queue.connection() as db:
            db.executemany("""INSERT INTO play_jobs(ticket,ordinal,clip,start,stop,fps,state)
                VALUES (?,?,?,?,?,?,'queued')""",
                [(self.ticket, i, *window) for i,window in enumerate(windows, 1)])
            if first != 1:
                db.execute("UPDATE play_jobs SET priority=1 WHERE ticket=? AND ordinal=?", (self.ticket, first))

    def items(self):
        with self.queue.connection() as db:
            return [dict(number=i, clip=name, startFrame=start, stopFrame=stop, fps=fps,
                         state=state, nextUp=bool(priority))
                    for i,name,start,stop,fps,state,priority in db.execute(
                        """SELECT ordinal,clip,start,stop,fps,state,priority FROM play_jobs
                           WHERE ticket=? ORDER BY ordinal""", (self.ticket,))]

    def resume(self):
        # Only called on a re-claimed ticket after the previous worker is gone.
        with self.queue.connection() as db:
            db.execute("""UPDATE play_jobs SET state='queued', result=NULL
                          WHERE ticket=? AND state IN ('running','failed')""", (self.ticket,))

    def prioritize(self, number):
        with self.queue.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("""SELECT 1 FROM play_jobs WHERE ticket=? AND ordinal=?
                                 AND state='queued'""",(self.ticket,number)).fetchone():
                return False
            db.execute("UPDATE play_jobs SET priority=(ordinal=?) WHERE ticket=?", (number,self.ticket))
        return True

    def claim(self):
        with self.queue.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT ordinal,clip,start,stop FROM play_jobs
                WHERE ticket=? AND state='queued' ORDER BY priority DESC,ordinal LIMIT 1""",
                (self.ticket,)).fetchone()
            if row:
                db.execute("UPDATE play_jobs SET state='running',priority=0 WHERE ticket=? AND ordinal=?",
                           (self.ticket,row[0]))
            return row

    def finish(self, number, play):
        state = "ready" if play.get("hasTrack") else "failed"
        if state == "failed" and play.get("assets", {}).get("filmTracks"):
            state = "film"
        with self.queue.connection() as db:
            db.execute("UPDATE play_jobs SET state=?, result=? WHERE ticket=? AND ordinal=?",
                       (state,json.dumps(play,allow_nan=False),self.ticket,number))

    def results(self):
        with self.queue.connection() as db:
            return [json.loads(row[0]) for row in db.execute(
                "SELECT result FROM play_jobs WHERE ticket=? ORDER BY ordinal", (self.ticket,))]
