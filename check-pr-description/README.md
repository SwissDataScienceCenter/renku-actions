# Check PR description

This action looks for a specific string in the target PR description and an
optional command following it.

## Usage

The command is made by multiple sections separated by a space, and it terminates
with the end of the line. The action is triggered by using `/deploy` at the beginning
of a line in the PR description.

### Specifying component versions

A renku component name followed by `=<ref>`, where `<ref>` is any valid
reference like a tag or a branch name (E.G. `renku-ui=0.11.9` or
`renku-notebooks=debug-with-vscode-k8s`).

The supported components are:
- `renku`
- `renku-gateway`
- `renku-notebooks`
- `renku-ui` (that includes the `renku-ui-server` component, since the version is
  aligned between the 2 components)
- `renku-data-services`
- `secrets-storage`
- `renku-search`

The reference will be stored in an output variable with the same name. For example,

```
/deploy renku-ui=0.11.9 renku=master
```

will deploy the tag `0.11.9` of `renku-ui` and the tip of the `master` branch of `renku`.

### Passing in additional values

You may pass in additional ad-hoc helm values to the deployment by adding a `yaml`
fenced code block anywhere in the PR description whose first line is the comment
`# renku-values` (any number of spaces before and after `#` is fine, e.g. `#renku-values`).
The rest of the block must be a YAML mapping, in the same format as a helm values
file. For example:

````
/deploy renku-ui=0.11.9

```yaml
# renku-values
sshProxy:
  enabled: true
tests:
  image:
    tag: my-test
```
````

The content of the block is exposed through the `extra-values` output and is
passed to helm as an additional values file (`-f`), so it takes precedence over
the default values. Only the first such block in the description is used; `yaml`
blocks without the `# renku-values` comment are ignored.

### Skipping tests

The `#notest` string will falsify the otherwise truthy variable named `test-enabled`,
skipping all the acceptance tests.

```
/deploy renku-ui=0.11.9 #notest
```

## Procedures for renku platform PRs

The process for using this action in renku PR reviews is outlined here:
https://renku.readthedocs.io/en/latest/how-to-guides/contributing/pull-requests.html
