# PF-012C · GCP reference lab

Use an isolated project and three same-zone Linux guests. The [optional Terraform module](../../deploy/gcp/README.md) includes cost, IAM, offline validation and teardown instructions. Record the image version, provider region, zone, machine type, vCPUs, memory, guest kernel, vNIC type, driver, queues and configured limits on each VM. The defaults use Debian 12, n2-standard-4 and Virtio. Revalidate quotas and supported NIC counts before any authorized deployment.

| VM | Management | Left test | Right test | Direct baseline |
|---|---|---|---|---|
| Client | 10.80.0.10 | 10.81.0.10 | — | 10.83.0.10 |
| Linux DUT | 10.80.0.20 | 10.81.0.20 | 10.82.0.20 | — |
| Server | 10.80.0.30 | — | 10.82.0.30 | 10.83.0.30 |

Each column is a separate custom VPC with a /24 subnet. The first NIC carries management. Test VPCs have no internet default routes. Only the DUT enables Compute Engine IP forwarding. The left and right VPCs route the opposite endpoint /32 to the local DUT NIC. The direct network has no DUT attachment.

Use OS Login with IAP TCP forwarding, for example `gcloud compute ssh pf-dut --zone=us-central1-a --tunnel-through-iap`. IAP SSH ingress is limited to 35.235.240.0/20. Only the DUT management IP can initiate internal client SSH in the template. Use a restricted short-lived, operator-managed SSH identity for that session and verify the host key. Do not enable agent forwarding. The test rules allow client-originated TCP/UDP 5201 and established replies.

Install the same PacketForge revision and iperf3 version, iproute2, ethtool and required libraries from a trusted staged bundle. Review [network setup](gcp-networking.md) and [validation](cloud-validation.md). Provider validation alone does not confirm project routes, IAM, performance or guest support.
