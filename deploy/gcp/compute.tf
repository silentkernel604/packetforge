resource "google_compute_instance" "vm" {
  for_each       = local.hosts
  name           = "pf-${each.key}"
  machine_type   = var.machine_types[each.key]
  can_ip_forward = each.key == "dut"
  tags           = ["pf-managed", "pf-${each.key}"]
  metadata       = { enable-oslogin = "TRUE", block-project-ssh-keys = "TRUE" }
  boot_disk {
    auto_delete = true
    initialize_params {
      image = var.image
      size  = 20
      type  = "pd-balanced"
    }
  }
  dynamic "network_interface" {
    for_each = each.value.networks
    content {
      subnetwork = google_compute_subnetwork.lab[network_interface.value].id
      network_ip = "${local.subnets[network_interface.value]}.${each.value.id}"
      nic_type   = var.nic_type
    }
  }
  lifecycle {
    precondition {
      condition     = startswith(var.zone, "${var.region}-")
      error_message = "The zone must belong to the chosen region."
    }
  }
}
