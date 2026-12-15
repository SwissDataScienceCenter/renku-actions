#!/usr/bin/env python3
#
# Usage: ./deploy_dev_renku -h
#
# Note: you can use the following environment variables to set defaults:
#
# RENKU_VALUES_FILE
# RENKU_RELEASE
# RENKU_NAMESPACE
# RENKU_ANONYMOUS_SESSIONS

import json
import os
import pprint
import re
import tempfile
import urllib.request
from argparse import ArgumentParser
from pathlib import Path
from subprocess import check_call

import json_merge_patch
import yaml
from packaging.version import Version

components = [
    "renku-gateway",
    "renku-notebooks",
    "renku-ui",
    "renku-data-services",
    "renku-search",
    "amalthea-sessions",
    "secrets-storage",
]


class RenkuRequirement(object):
    """Class for handling custom renku requirements."""

    def __init__(self, component, version, tempdir):
        self.component = component
        self.tempdir = tempdir

        self.version_ = version
        self.is_git_ref = False
        if version.startswith("@"):
            # this is a git ref
            self.is_git_ref = True

    @property
    def ref(self):
        if self.is_git_ref:
            return self.version_.strip("@")
        return None

    @property
    def version(self):
        if self.is_git_ref:
            self.clone()
            self.chartpress(skip_build=True)
            with open(
                self.repo_dir / "helm-chart" / self.component / "Chart.yaml"
            ) as f:
                chart = yaml.load(f, Loader=yaml.SafeLoader)
            return chart.get("version")
        return self.version_

    @property
    def values(self) -> dict:
        self.clone()
        self.chartpress(skip_build=True)
        with open(self.repo_dir / "helm-chart" / self.component / "values.yaml") as f:
            values = yaml.load(f, Loader=yaml.SafeLoader)
        return values

    @property
    def helm_repo(self):
        if self.ref:
            return f"file://{self.tempdir}/{self.repo}/helm-chart/{self.component}"
        return "https://swissdatasciencecenter.github.io/helm-charts/"

    # handle the special case of renku-python
    @property
    def repo(self):
        if self.component == "renku-core":
            return "renku-python"
        if self.component == "secrets-storage":
            return "renku-data-services"
        return self.component

    @property
    def repo_url(self):
        if self.component == "renku-core":
            return "https://github.com/SwissDataScienceCenter/renku-python.git"
        if self.component == "amalthea-sessions":
            return "https://github.com/SwissDataScienceCenter/amalthea.git"
        if self.component == "secrets-storage":
            return "https://github.com/SwissDataScienceCenter/renku-data-services.git"
        return f"https://github.com/SwissDataScienceCenter/{self.component}.git"

    @property
    def repo_dir(self):
        return Path(f"{self.tempdir}/{self.repo}")

    def clone(self):
        """Clone repo and reset to ref."""
        if not self.repo_dir.exists():
            check_call(
                [
                    "git",
                    "clone",
                    self.repo_url,
                    self.repo_dir,
                ]
            )
        check_call(["git", "checkout", self.ref], cwd=self.repo_dir)

    def chartpress(self, skip_build=False):
        """Run chartpress."""
        check_call(
            ["helm", "dep", "update", f"helm-chart/{self.component}"], cwd=self.repo_dir
        )
        cmd = ["chartpress", "--push"]
        if skip_build:
            cmd.append("--skip-build")
        check_call(cmd, cwd=self.repo_dir)

    def update_values(self, values_file: Path) -> dict:
        with open(values_file, "r") as f:
            old_values = yaml.load(f, Loader=yaml.SafeLoader)
        new_values = json_merge_patch.merge(old_values, self.values)
        with open(values_file, "w") as f:
            yaml.dump(new_values, f, default_flow_style=False)
        return self.values

    def setup(self):
        """Checkout the repo and run chartpress."""
        self.clone()
        self.chartpress()


def configure_component_versions(component_versions: dict, values_file: Path) -> dict:
    """
    Builds and updates the components images into the Renku values file.
    """
    patches = {}
    for component, version in component_versions.items():
        if version:
            # form and set up the requirement
            req = RenkuRequirement(component.replace("_", "-"), version, tempdir)
            if req.ref:
                req.setup()
                patches[component] = req.update_values(values_file)
            if component == "amalthea_sessions":
                reqs_path = tempdir / "renku" / "helm-chart/renku/requirements.yaml"
                with open(reqs_path) as f:
                    reqs = yaml.load(f, Loader=yaml.SafeLoader)
                for dep in reqs["dependencies"]:
                    if dep["name"] == component.replace("_", "-"):
                        dep["version"] = req.version
                        dep["repository"] = req.helm_repo
                with open(reqs_path, "w") as f:
                    yaml.dump(reqs, f)
    return patches


def parse_extra_values(extra_values):
    """Parse the extra values (a YAML document) into a dictionary."""
    if not extra_values or not extra_values.strip():
        return {}
    parsed = yaml.load(extra_values, Loader=yaml.SafeLoader)
    if parsed is None:
        return {}
    if not isinstance(parsed, dict):
        raise ValueError(
            f"The extra values must be a YAML mapping, got {type(parsed).__name__}"
        )
    return parsed


def set_rp_version(values_file, extra_values):
    """Set appropriate renku-python release candidate version in values if full version isn't released yet."""
    with open(values_file) as f:
        values = yaml.load(f, Loader=yaml.SafeLoader)

    def _cli_version(vals):
        return ((vals.get("global") or {}).get("renku") or {}).get("cli_version")

    if _cli_version(values) or _cli_version(extra_values):
        print("CLI version for new projects is overridden in values file.")
        return

    # get current rp versions from pypi
    with urllib.request.urlopen("https://pypi.org/pypi/renku/json") as f:
        rp_pypi_data = json.load(f)

    # get newest version available
    newest_version = sorted([Version(k) for k in rp_pypi_data["releases"].keys()])[-1]

    print(f"Setting renku cli version to {newest_version}")

    if "global" not in values:
        values["global"] = {}

    if "renku" not in values["global"]:
        values["global"]["renku"] = {}

    values["global"]["renku"]["cli_version"] = str(newest_version)

    with open(values_file, "w") as f:
        yaml.dump(values, f, default_flow_style=False)


if __name__ == "__main__":
    parser = ArgumentParser()
    for component in components:
        default = os.environ.get(component.replace("-", "_"))
        parser.add_argument(
            f"--{component}",
            help=f"Version or ref for {component}",
            default=default if default else None,
        )
    parser.add_argument(
        "--renku", help="Main chart ref", default=os.environ.get("renku")
    )
    parser.add_argument(
        "--values-file",
        help="Value file path",
        default=os.environ.get("RENKU_VALUES_FILE"),
    )
    parser.add_argument(
        "--namespace",
        help="Namespace for this release",
        default=os.environ.get("RENKU_NAMESPACE"),
    )
    parser.add_argument(
        "--extra-values",
        help="Additional helm values as a YAML document",
        default=os.environ.get("extra_values"),
    )
    parser.add_argument(
        "--release", help="Release name", default=os.environ.get("RENKU_RELEASE")
    )

    args = parser.parse_args()
    extra_values = parse_extra_values(args.extra_values)
    component_versions = {
        a: b for a, b in vars(args).items() if a.replace("_", "-") in components
    }

    tempdir_ = tempfile.TemporaryDirectory()
    tempdir = Path(tempdir_.name)

    renku_dir = tempdir / "renku"
    values_file = renku_dir / "helm-chart/renku/values.yaml"

    ## 1. clone the renku repo
    renku_req = RenkuRequirement(
        component="renku", version=args.renku or "@master", tempdir=tempdir
    )
    renku_req.clone()

    ## 2. set the chosen versions in the values.yaml file
    values_patches = configure_component_versions(component_versions, values_file)

    ## 3. render the renku chart for deployment
    renku_req.chartpress()

    ## 4. set renku-python release candidate version if applicable
    set_rp_version(args.values_file, extra_values)

    ## 5. deploy
    values_file = args.values_file
    release = args.release
    namespace = args.namespace or release

    print(f'*** Dependencies for release "{release}" under namespace "{namespace}" ***')
    pprint.pp(values_patches)

    helm_command = [
        "helm",
        "upgrade",
        "--install",
        release,
        "./renku",
        "-f",
        values_file,
        "--namespace",
        namespace,
        "--timeout",
        "20m",
        "--wait",
        "--wait-for-jobs",
    ]

    if os.getenv("TEST_ARTIFACTS_PATH"):
        helm_command += [
            "--set",
            f'tests.resultsS3.filename={os.getenv("TEST_ARTIFACTS_PATH")}',
        ]

    # pass additional values to the deployment
    if extra_values:
        extra_values_file = tempdir / "extra-values.yaml"
        with open(extra_values_file, "w") as f:
            yaml.dump(extra_values, f, default_flow_style=False)
        print("*** Extra values ***")
        print(yaml.dump(extra_values, default_flow_style=False))
        helm_command += ["-f", str(extra_values_file)]

    # deploy the main chart
    check_call(
        helm_command,
        cwd=renku_dir / "helm-chart",
    )

    tempdir_.cleanup()
