import { execFileSync } from "child_process";
import fs from "fs";
import path from "path";

/** Grant the e2e identities their roles and prepare the tampered v7.2 source
 * files used by the synchronisation acceptance test (PRD-AC-010). */
export default async function globalSetup() {
  const env = {
    ...process.env,
    PGHOST: process.env.PGHOST ?? "localhost",
    PGPORT: process.env.PGPORT ?? "5432",
    PGUSER: process.env.PGUSER ?? "postgres",
    PGPASSWORD: process.env.PGPASSWORD ?? "pg",
    PGDATABASE: process.env.PGDATABASE ?? "estimator",
  };
  const sql = `
    INSERT INTO auth.app_user (user_id, email) VALUES
      ('e2e-admin@zennify.com','e2e-admin@zennify.com'),
      ('e2e-estimator@zennify.com','e2e-estimator@zennify.com')
    ON CONFLICT (user_id) DO NOTHING;
    INSERT INTO auth.user_role (user_id, role_code, granted_by)
    SELECT 'e2e-admin@zennify.com', role_code, 'e2e-setup' FROM auth.app_role
    ON CONFLICT DO NOTHING;
    INSERT INTO auth.user_role (user_id, role_code, granted_by) VALUES
      ('e2e-estimator@zennify.com','ESTIMATOR','e2e-setup')
    ON CONFLICT DO NOTHING;
  `;
  execFileSync("psql", ["-v", "ON_ERROR_STOP=1", "-h", env.PGHOST, "-p", env.PGPORT, "-U", env.PGUSER, "-d", env.PGDATABASE, "-c", sql], { env });

  const target = path.resolve(__dirname, "../build/e2e-sources-v72");
  if (!fs.existsSync(path.join(target, ".ready"))) {
    execFileSync(path.resolve(__dirname, "../.venv/bin/python"), [path.resolve(__dirname, "prepare_v72.py"), target], {
      stdio: "inherit",
    });
  }
}
