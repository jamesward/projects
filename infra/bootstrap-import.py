#!/usr/bin/env python3
"""Prepares the import of what Git sync already uses into the `bootstrap` stack, and changes nothing on AWS.

It makes the import template (`pkl eval -p step=import bootstrap.pkl`), checks that each resource in it is what's on AWS now (roles,
their policies, sync configurations), and writes the files that `aws cloudformation create-change-set
--change-set-type IMPORT` takes. It exits 1 at the first resource that differs: importing that template would leave the stack drifted,
and its first update would change what nobody meant to change. Then it prints the commands to run, which the owner runs
(FACTORY.md "AWS bootstrap stack").

Run it from anywhere, with the AWS CLI signed in to the account: ./infra/bootstrap-import.py [--out DIR]
"""
import argparse
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REGION = "us-east-1"
STACK = "bootstrap"


def aws(*args):
    return json.loads(subprocess.check_output(["aws", *args, "--output", "json", "--region", REGION]))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="/tmp/bootstrap-import", help="where to write the template and the import files")
    out = pathlib.Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)

    template = subprocess.check_output(["pkl", "eval", "-p", "step=import", "-f", "json", "bootstrap.pkl"], cwd=HERE, stderr=subprocess.DEVNULL)
    t = json.loads(template)
    resources = t["Resources"]
    account = aws("sts", "get-caller-identity")["Account"]
    # The repository links stay outside the stack (bootstrap.pkl says why): each `<Stack>LinkId` parameter is the link whose sync
    # configuration deploys that stack.
    syncs = {}
    for link in aws("codeconnections", "list-repository-links")["RepositoryLinks"]:
        for c in aws("codeconnections", "list-sync-configurations", "--repository-link-id", link["RepositoryLinkId"],
                     "--sync-type", "CFN_STACK_SYNC")["SyncConfigurations"]:
            syncs[c["ResourceName"]] = c
    params = {}
    for r in t["Resources"].values():
        if r["Type"] == "AWS::CodeStarConnections::SyncConfiguration":
            stack = r["Properties"]["ResourceName"]
            if stack not in syncs:
                sys.exit(f"no sync configuration deploys {stack}")
            params[r["Properties"]["RepositoryLinkId"]["Ref"]] = syncs[stack]["RepositoryLinkId"]
    if set(params) != set(t.get("Parameters", {})):
        sys.exit(f"parameters {sorted(t.get('Parameters', {}))}, but sync configurations name {sorted(params)}")

    def resolve(x):
        if isinstance(x, dict):
            if "Fn::Sub" in x:
                return x["Fn::Sub"].replace("${AWS::Partition}", "aws").replace("${AWS::Region}", REGION).replace("${AWS::AccountId}", account)
            if x.get("Ref") == "AWS::AccountId":
                return account
            if "Ref" in x and x["Ref"] in params:
                return params[x["Ref"]]
            if "Ref" in x or "Fn::GetAtt" in x:
                return x
            return {k: resolve(v) for k, v in x.items()}
        if isinstance(x, list):
            return [resolve(v) for v in x]
        return x

    def same(x):
        # IAM doesn't keep the order of a list of values (a role's principals came back in another order), and in a policy it doesn't
        # matter.
        if isinstance(x, dict):
            return {k: same(v) for k, v in x.items()}
        if isinstance(x, list):
            items = [same(v) for v in x]
            return sorted(items) if all(isinstance(v, str) for v in items) else items
        return x

    def check(what, mine, live):
        if same(mine) != same(live):
            sys.exit(f"{what} differs\n  template: {json.dumps(mine)}\n  on AWS:   {json.dumps(live)}")
        print(f"ok  {what}")

    def policy_arn(p):
        return f"arn:aws:iam::{account}:policy{p.get('Path', '/')}{p['ManagedPolicyName']}"

    def role_arn(p):
        return f"arn:aws:iam::{account}:role{p.get('Path', '/')}{p['RoleName']}"

    to_import = []
    for key, r in resources.items():
        if r.get("DeletionPolicy") != "Retain":
            sys.exit(f"{key}: an imported resource needs DeletionPolicy Retain")
        p, kind = resolve(r["Properties"]), r["Type"]
        if kind == "AWS::IAM::Role":
            name = p["RoleName"]
            live = aws("iam", "get-role", "--role-name", name)["Role"]
            check(f"{key} path", p.get("Path", "/"), live["Path"])
            check(f"{key} description", p.get("Description", ""), live.get("Description", ""))
            check(f"{key} trust policy", p["AssumeRolePolicyDocument"], live["AssumeRolePolicyDocument"])
            inline = {n: aws("iam", "get-role-policy", "--role-name", name, "--policy-name", n)["PolicyDocument"]
                      for n in aws("iam", "list-role-policies", "--role-name", name)["PolicyNames"]}
            check(f"{key} inline policies", {q["PolicyName"]: q["PolicyDocument"] for q in p.get("Policies", [])}, inline)
            attached_here = [policy_arn(q["Properties"]) for q in resources.values()
                             if q["Type"] == "AWS::IAM::ManagedPolicy" and {"Ref": key} in q["Properties"].get("Roles", [])]
            attached = [a["PolicyArn"] for a in aws("iam", "list-attached-role-policies", "--role-name", name)["AttachedPolicies"]]
            check(f"{key} attached policies", sorted(p.get("ManagedPolicyArns", []) + attached_here), sorted(attached))
            to_import.append((key, kind, {"RoleName": name}))
        elif kind == "AWS::IAM::ManagedPolicy":
            arn = policy_arn(p)
            live = aws("iam", "get-policy", "--policy-arn", arn)["Policy"]
            doc = aws("iam", "get-policy-version", "--policy-arn", arn, "--version-id", live["DefaultVersionId"])["PolicyVersion"]["Document"]
            check(f"{key} document", p["PolicyDocument"], doc)
            check(f"{key} description", p.get("Description", ""), live.get("Description", ""))
            to_import.append((key, kind, {"PolicyArn": arn}))
        elif kind == "AWS::CodeStarConnections::SyncConfiguration":
            s = syncs[p["ResourceName"]]
            role = resolve(resources[p["RoleArn"]["Fn::GetAtt"][0]]["Properties"])
            settings = ["Branch", "ConfigFile", "TriggerResourceUpdateOn", "PublishDeploymentStatus", "RepositoryLinkId"]
            check(f"{key} settings", [p[k] for k in settings] + [role_arn(role)], [s[k] for k in settings] + [s["RoleArn"]])
            to_import.append((key, kind, {"ResourceName": p["ResourceName"], "SyncType": p["SyncType"]}))
        else:
            sys.exit(f"{key}: {kind} isn't something this script knows how to check")

    (out / "template.json").write_bytes(template)
    (out / "resources.json").write_text(json.dumps(
        [{"ResourceType": kind, "LogicalResourceId": key, "ResourceIdentifier": ident} for key, kind, ident in to_import], indent=2) + "\n")
    (out / "parameters.json").write_text(json.dumps(
        [{"ParameterKey": k, "ParameterValue": v} for k, v in sorted(params.items())], indent=2) + "\n")
    print(f"\n{len(to_import)} resources are as the template says. Wrote {out}/template.json, resources.json and parameters.json.")
    print(f"""To import them, as FACTORY.md "AWS bootstrap stack" says:

  aws cloudformation create-change-set --region {REGION} --stack-name {STACK} --change-set-name import --change-set-type IMPORT \\
    --template-body file://{out}/template.json --capabilities CAPABILITY_NAMED_IAM \\
    --resources-to-import file://{out}/resources.json --parameters file://{out}/parameters.json
  aws cloudformation wait change-set-create-complete --region {REGION} --stack-name {STACK} --change-set-name import
  aws cloudformation describe-change-set --region {REGION} --stack-name {STACK} --change-set-name import \\
    --query 'Changes[].ResourceChange.[Action,LogicalResourceId,PhysicalResourceId]' --output table
  aws cloudformation execute-change-set --region {REGION} --stack-name {STACK} --change-set-name import
  aws cloudformation wait stack-import-complete --region {REGION} --stack-name {STACK}""")


if __name__ == "__main__":
    main()
