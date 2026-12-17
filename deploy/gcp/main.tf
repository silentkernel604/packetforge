terraform {
  required_version = ">= 1.6, < 2.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}
provider "google" {
  project = var.project
  region  = var.region
  zone    = var.zone
}

locals {
  # NIC zero is always management. All data NICs use different VPCs.
  subnets = { mgmt = "10.80.0", left = "10.81.0", right = "10.82.0", direct = "10.83.0" }
  hosts = {
    client = { id = 10, networks = ["mgmt", "left", "direct"] }
    dut    = { id = 20, networks = ["mgmt", "left", "right"] }
    server = { id = 30, networks = ["mgmt", "right", "direct"] }
  }
}
