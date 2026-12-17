# Linux validation

Use an operator-prepared transparent two-port forwarding path. Record bridge membership, VLANs, netfilter policy, qdiscs and offloads. Confirm no XDP program owns either port. Verify both endpoint directions and capture ingress and egress counters. Use the [Linux command](../../benchmarks/README.md#run-the-frame-matrix). The runner does not create a bridge or change routing. Account for GRO and GSO when reconciling host packet counts against frames.
