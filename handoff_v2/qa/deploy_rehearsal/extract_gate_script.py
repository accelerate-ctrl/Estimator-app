"""Print the estimator-db-gate job's script exactly as Terraform gives it to the container, with
the two IAM database user names substituted. Usage: extract_gate_script.py <api user> <jobs user>"""
import os, re, sys
TF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "infra", "modules", "estimator", "main.tf")
s = open(TF).read()
block = s[s.index('resource "google_cloud_run_v2_job" "db_gate"'):]
lines = re.search(r'args = \["sh", "-c", <<-EOT\n(.*?)\n\s*EOT', block, re.S).group(1).split("\n")
ind = min(len(l) - len(l.lstrip()) for l in lines if l.strip())     # <<-EOT strips the common indentation
script = "\n".join(l[ind:] for l in lines)
script = script.replace("${google_sql_user.api.name}", sys.argv[1]).replace("${google_sql_user.jobs.name}", sys.argv[2])
assert "${" not in script.replace("$${", ""), "an interpolation was not substituted"
print(script.replace("$${", "${"))
