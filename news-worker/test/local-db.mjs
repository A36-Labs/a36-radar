// Test double for the D1 binding. Only this local adapter controls SQLite transactions.
import {DatabaseSync} from "node:sqlite";
import {readFileSync} from "node:fs";

export class LocalDB {
  db = new DatabaseSync(":memory:");
  newsBatches = 0;
  beforeNews = null;
  fail = null;

  constructor() {
    this.db.function("unixepoch", () => Math.floor(Date.now() / 1000));
    for (const name of ["0001_public_news", "0002_immutable_discovery", "0003_ingest_nonce", "0004_review_expiry"]) {
      this.db.exec(readFileSync(new URL("../../migrations/" + name + ".sql", import.meta.url), "utf8"));
    }
  }

  prepare(sql) {
    const statement = this.db.prepare(sql);
    let params = [];
    return {
      sql,
      bind(...values) { params = values; return this; },
      async first() { return statement.get(...params) ?? null; },
      execute: () => ({success:true, results:statement.all(...params)}),
    };
  }

  async batch(commands) {
    const news = commands.at(-1).sql.startsWith("INSERT INTO news_sync");
    if (news) {
      this.newsBatches++;
      if (this.beforeNews) await this.beforeNews();
    }
    this.db.exec("BEGIN IMMEDIATE");
    let result;
    try {
      result = commands.map((c, i) => {
        if ((news && this.fail === "mid" && i === commands.length - 1) ||
            (!news && this.fail === "auth")) throw new Error("simulated failure");
        return c.execute();
      });
      this.db.exec("COMMIT");
    } catch (err) {
      this.db.exec("ROLLBACK");
      throw err;
    }
    if (news && this.fail === "lost") throw new Error("simulated lost response");
    return result;
  }

  head() { return this.db.prepare("SELECT * FROM news_sync").get(); }
  rows() { return this.db.prepare("SELECT * FROM current_news ORDER BY id").all(); }
  nonces() { return this.db.prepare("SELECT count(*) n FROM news_ingest_nonce").get().n; }
}
