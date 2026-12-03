# Architecture

CloudFormation stacks under `stacks/<domain>/` own resources and stable output contracts.
The five-column catalog (`stacks/catalog.conf`) owns order and environment enablement;
directories own responsibility. Deployment identities live in `stacks/bootstrap/`, outside
the catalog, and change only through the guarded operator script `scripts/bootstrap.sh`.
Guard rule sets in `policies/` own static policy checks, selected by template location.
Standalone Python owns local governance and validation; Bash/AWS CLI owns the change-set
workflow.

Bitbucket runs a credential-free validation step before every deploying step; deployment
steps use OIDC and the AWS CLI image only. The CI provider chosen at initialization validates (Bitbucket by default). No generated application
imports AgentReady. See [engineering](infrastructure/ENGINEERING.md) for catalog, OIDC,
configuration, preflight, review, failure and rollback contracts, and
[ADR 0003](adr/0003-validated-pipeline-and-guarded-bootstrap.md).
