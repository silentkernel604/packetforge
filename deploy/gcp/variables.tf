variable "project" { type = string }
variable "region" {
  type    = string
  default = "us-central1"
}
variable "zone" {
  type    = string
  default = "us-central1-a"
}
variable "machine_types" {
  type    = object({ client = string, dut = string, server = string })
  default = { client = "n2-standard-4", dut = "n2-standard-4", server = "n2-standard-4" }
}
variable "image" {
  type    = string
  default = "debian-cloud/debian-12"
}
variable "nic_type" {
  type    = string
  default = "VIRTIO_NET"
  validation {
    condition     = contains(["GVNIC", "VIRTIO_NET"], var.nic_type)
    error_message = "Select a supported guest NIC."
  }
}
