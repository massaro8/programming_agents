# Context-Efficiency

Use stacks/<domain>/ and stacks/catalog.conf for CloudFormation resources, stacks/bootstrap/ for IAM bootstrap templates kept out of the catalog, and policies/ for Guard rules. Verify resource properties and references with cfn-lint and selected security constraints with cfn-guard. Keep checks offline. Review stateful replacement and retention explicitly.
