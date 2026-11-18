# Local tools

Repository scripts use the Python standard library; checks that parse YAML run with the
interpreter that provides cfn-lint (PyYAML is a cfn-lint dependency). cfn-lint and
cfn-guard are required for verification; missing tools are failures. Explicit
`python scripts/project.py bootstrap` prepares missing tools in `.tools` with pinned versions
(initial installation needs network access). The CI validation step pins cfn-lint and
verifies the Guard archive checksum; deployment steps install nothing. Do not add
runtime dependencies on AgentReady or silently install global tools.
