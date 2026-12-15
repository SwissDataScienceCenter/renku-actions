"""Extract the extra helm values from a PR description.

The values are taken from the first ```yaml fenced code block whose first line is
the comment `# renku-values` (any number of spaces before and after `#`).

The PR description is read from stdin and the content of the block (if any) is
written to stdout. Nothing is written if there is no such block.
"""

import re
import sys

RENKU_VALUES_BLOCK = re.compile(
    r"^``` *yaml\n *# *renku-values\n(.*?)```", re.MULTILINE | re.DOTALL
)


def extract_renku_values(body: str) -> str:
    match = RENKU_VALUES_BLOCK.search(body.replace("\r\n", "\n"))
    return match.group(1) if match else ""


if __name__ == "__main__":
    sys.stdout.write(extract_renku_values(sys.stdin.read()))
