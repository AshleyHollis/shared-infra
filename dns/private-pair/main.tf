# Manually managed, outside the automatic shared deployment. No tunnel dependency.
terraform {
  required_version = ">= 1.7.0"

  required_providers {
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "= 5.19.1"
    }
  }

  backend "azurerm" {
    resource_group_name  = "rg-ytsummarizer-tfstate"
    storage_account_name = "stytsummarizertfstate"
    container_name       = "tfstate"
    key                  = "private-pair.tfstate"
    use_oidc             = true
    use_azuread_auth     = true
  }
}

# Reads CLOUDFLARE_API_TOKEN only in the authorized operator environment.
provider "cloudflare" {}

variable "zone_id" {
  type        = string
  nullable    = false
  description = "Confirmed Cloudflare zone ID for ashleyhollis.com."
  validation {
    condition     = can(regex("^[0-9a-f]{32}$", var.zone_id))
    error_message = "Use a 32-character lowercase hexadecimal zone ID."
  }
}

variable "labels" {
  type        = list(string)
  nullable    = false
  description = "Two distinct literal labels under ashleyhollis.com, supplied privately."
  validation {
    condition = length(var.labels) == 2 && length(distinct(var.labels)) == 2 && alltrue([
      for label in var.labels : can(regex("^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$", label))
    ])
    error_message = "Supply exactly two unique lowercase DNS labels; no wildcard, apex or nested names."
  }
}

variable "third_label" {
  type        = string
  default     = null
  description = "Optional third literal label. Omit to preserve the two-record configuration."
  validation {
    condition     = var.third_label == null ? true : can(regex("^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$", var.third_label))
    error_message = "Supply a lowercase DNS label or omit third_label."
  }
}

variable "address" {
  type        = string
  nullable    = false
  description = "Verified, reserved RFC 1918 address of the HTTPS listener."
  validation {
    condition = try(
      cidrhost("${var.address}/32", 0) == var.address &&
      can(regex("^(10|172[.](1[6-9]|2[0-9]|3[01])|192[.]168)[.]", var.address)),
      false
    )
    error_message = "A canonical IPv4 address in 10/8, 172.16/12 or 192.168/16 is required."
  }
}

resource "cloudflare_dns_record" "private_pair" {
  # Preserve the existing label-keyed state addresses, including during expansion.
  for_each = toset(var.third_label == null ? var.labels : concat(var.labels, [var.third_label]))

  lifecycle {
    precondition {
      condition     = var.third_label == null ? true : !contains(var.labels, var.third_label)
      error_message = "The third label must be distinct from the first two."
    }
  }

  zone_id = var.zone_id
  name    = "${each.key}.ashleyhollis.com"
  type    = "A"
  content = var.address
  ttl     = 300
  proxied = false
}
