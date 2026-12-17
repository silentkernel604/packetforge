resource "google_compute_network" "lab" {
  for_each                        = local.subnets
  name                            = "pf-${each.key}"
  auto_create_subnetworks         = false
  delete_default_routes_on_create = each.key != "mgmt"
}
resource "google_compute_subnetwork" "lab" {
  for_each      = local.subnets
  name          = "pf-${each.key}"
  network       = google_compute_network.lab[each.key].id
  ip_cidr_range = "${each.value}.0/24"
}
resource "google_compute_route" "via_dut" {
  for_each    = { left = "10.82.0.30/32", right = "10.81.0.10/32" }
  name        = "pf-via-dut-${each.key}"
  network     = google_compute_network.lab[each.key].id
  dest_range  = each.value
  next_hop_ip = "${local.subnets[each.key]}.20"
  depends_on  = [google_compute_instance.vm]
}
resource "google_compute_firewall" "ssh" {
  for_each      = { iap = "35.235.240.0/20", controller = "10.80.0.20/32" }
  name          = "pf-ssh-${each.key}"
  network       = google_compute_network.lab["mgmt"].id
  source_ranges = [each.value]
  target_tags   = each.key == "iap" ? ["pf-managed"] : ["pf-client"]
  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
}
resource "google_compute_firewall" "test" {
  for_each      = { left = "10.81.0.10/32", right = "10.81.0.10/32", direct = "10.83.0.10/32" }
  name          = "pf-iperf-${each.key}"
  network       = google_compute_network.lab[each.key].id
  source_ranges = [each.value]
  target_tags   = ["pf-dut", "pf-server"]
  dynamic "allow" {
    for_each = ["tcp", "udp"]
    content {
      protocol = allow.value
      ports    = ["5201"]
    }
  }
}
