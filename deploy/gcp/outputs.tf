output "private_addresses" {
  value = { for name, vm in google_compute_instance.vm : name => zipmap(local.hosts[name].networks, vm.network_interface[*].network_ip) }
}
