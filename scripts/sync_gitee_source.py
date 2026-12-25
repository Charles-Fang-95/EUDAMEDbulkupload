"""Mirror only a published GitHub tag and its history. Run from a full checkout."""
import os
import re
import subprocess
import sys

GITEE = "https://gitee.com/Charles-Fang-95/EUDAMEDbulkupload.git"
MAIN = "refs/heads/main"
# The original Gitee Release created this specific tag on the stale v0.7.1 branch.
# A concurrent change, another tag or a different source must never be overwritten.
REPAIR = ("v1.0.10", "79eeaeca298cdbec3e5cdc2d43ee9c7d3d42efa6",
          "b5113bc2fa24db6cad37ce5df13300d0cf36e649")

# The helper receives the secret from the job environment, never the URL or argv.
AUTH = ("-c", "credential.helper=", "-c",
        """credential.helper=!f() { if test "$1" = get; then printf '%s\\n' 'username=Charles-Fang-95' "password=$GITEE_TOKEN"; fi; }; f""",
        "-c", "http.followRedirects=false")


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def refs(remote, tag_ref):
    result = git(*AUTH, "ls-remote", remote, MAIN, tag_ref, tag_ref + "^{}")
    return {name: oid for oid, name in (line.split() for line in result.splitlines())}


def ancestor(old, new):
    rc = subprocess.run(["git", "merge-base", "--is-ancestor", old, new]).returncode
    if rc not in (0, 1):
        raise RuntimeError("Unknown Gitee history. Check the full checkout and remote before retrying.")
    return rc == 0


def sync(tag, expected=None, *, remote=GITEE):
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Expected a release tag vX.Y.Z")
    ref = "refs/tags/" + tag
    # A manual GitHub Release can create the tag after checkout.
    git("fetch", "--no-tags", "origin", ref)
    obj = git("rev-parse", "FETCH_HEAD")
    commit = git("rev-parse", "FETCH_HEAD^{commit}")
    if expected and expected != commit:
        raise RuntimeError(f"GitHub {tag} points to {commit}, not the build commit {expected}")
    current = refs(remote, ref)
    old_tag = current.get(ref)
    old_commit = current.get(ref + "^{}", old_tag)
    tag_options = []
    if old_tag and old_commit != commit:
        if (tag, old_tag, commit) != REPAIR:
            raise RuntimeError(f"Gitee {tag} already points to {old_commit}. No refs changed.")
        tag_options.append(f"--force-with-lease={ref}:{old_tag}")

    main = current.get(MAIN)
    push = (*AUTH, "push", "--no-follow-tags", remote)
    if not main or (main != commit and ancestor(main, commit)):
        git(*push, f"{commit}:{MAIN}")
    elif main != commit and not ancestor(commit, main):
        raise RuntimeError("Gitee main diverged. No refs changed.")
    if old_commit != commit:
        # Separate pushes permit retry after a partial transfer on servers without atomic push.
        git(*AUTH, "push", "--no-follow-tags", *tag_options, remote, f"{obj}:{ref}")

    final = refs(remote, ref)
    if final.get(ref + "^{}", final.get(ref)) != commit or not ancestor(commit, final[MAIN]):
        raise RuntimeError("Gitee release source verification failed")
    print(f"Verified Gitee {tag} at {commit}, main at {final[MAIN]}")


if __name__ == "__main__":
    if not os.environ.get("GITEE_TOKEN"):
        sys.exit("Missing GITEE_TOKEN for source sync")
    os.environ["GIT_TERMINAL_PROMPT"] = "0"
    sync(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
