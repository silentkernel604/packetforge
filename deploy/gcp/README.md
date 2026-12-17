# Optional GCP lab

This module is opt-in and creates billable resources if applied. Use a dedicated project with Compute Engine, IAP and OS Login enabled. Authenticate locally with Application Default Credentials. Grant only the required project networking, VM creation, OS Login and IAP tunnel permissions. Do not embed keys, commit state or pass credentials in tfvars.

From this directory, check syntax and provider compatibility without accessing a project.

```sh
terraform fmt -check
terraform init -backend=false -input=false
terraform validate
```

For an approved deployment, copy terraform.tfvars.example to terraform.tfvars. Choose a single zone and machine types supporting at least three NICs. The image must support the selected NIC. Use a prepared image or stage software over IAP. There is no external IP, Cloud NAT or package mirror in this template. Check quota and subnet conflicts. Secure local state or configure a restricted encrypted backend, initialize again and review `terraform plan -out=lab.tfplan`. Only after explicit cost and deployment approval run `terraform apply lab.tfplan`. Inspect `terraform output private_addresses` and follow the [guest setup](../../docs/validation/gcp-networking.md). The module leaves guest forwarding, routes, credentials and services under operator control.

The three machines, boot disks, image storage, traffic, logging and any added NAT or inter-zone services may incur charges. Check current regional prices, set budget alerts and a deletion deadline before deployment. Alerts do not cap usage. Stop tests promptly. Stopped machines can still incur storage charges.

## Teardown

Stop only lab processes. Export redacted evidence privately. From the same project, directory and state, inspect `terraform plan -destroy`, then use `terraform destroy` and review the interactive confirmation. Check that `terraform state list` is empty and verify removal of instances, disks, networks, subnetworks, routes and firewall rules in the project. Delete separately managed snapshots, staging storage and credentials when no longer needed. Keep state until deletion is verified.
