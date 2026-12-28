mock_provider "cloudflare" {}

variables {
  zone_id     = "00000000000000000000000000000000"
  labels      = ["example-one", "example-two"]
  third_label = "example-three"
  address     = "192.168.250.12"
}

run "private_sites" {
  command = plan
  assert {
    condition = length(cloudflare_dns_record.private_pair) == 3 && alltrue([
      for key, record in cloudflare_dns_record.private_pair :
      record.name == "${key}.int.ashleyhollis.com" && record.type == "A" &&
      record.content == var.address && record.proxied == false &&
      record.ttl == 300 && record.zone_id == var.zone_id
    ])
    error_message = "Expected only the specified trio of DNS-only A records."
  }
}

run "accept_address_0" {
  command = plan
  variables {
    address = "10.1.2.3"
  }
}

run "accept_address_1" {
  command = plan
  variables {
    address = "172.31.8.5"
  }
}

run "reject_address_2" {
  command = plan
  variables {
    address = "172.32.8.5"
  }
  expect_failures = [var.address]
}

run "reject_address_3" {
  command = plan
  variables {
    address = "172.15.8.5"
  }
  expect_failures = [var.address]
}

run "reject_address_4" {
  command = plan
  variables {
    address = "203.0.113.10"
  }
  expect_failures = [var.address]
}

run "reject_address_5" {
  command = plan
  variables {
    address = "192.168.999.10"
  }
  expect_failures = [var.address]
}

run "reject_address_6" {
  command = plan
  variables {
    address = "192.168.01.10"
  }
  expect_failures = [var.address]
}

run "reject_address_7" {
  command = plan
  variables {
    address = "192.168.1.10/24"
  }
  expect_failures = [var.address]
}

run "reject_address_8" {
  command = plan
  variables {
    address = "127.0.0.1"
  }
  expect_failures = [var.address]
}

run "reject_address_9" {
  command = plan
  variables {
    address = "fd00::1"
  }
  expect_failures = [var.address]
}

run "reject_labels_10" {
  command = plan
  variables {
    labels = ["*", "example-two"]
  }
  expect_failures = [var.labels]
}

run "reject_labels_11" {
  command = plan
  variables {
    labels = ["example-one", "example-one"]
  }
  expect_failures = [var.labels]
}

run "reject_labels_12" {
  command = plan
  variables {
    labels = ["example-one", "two.sub"]
  }
  expect_failures = [var.labels]
}

run "reject_labels_13" {
  command = plan
  variables {
    labels = ["a", "b", "c"]
  }
  expect_failures = [var.labels]
}

run "reject_zone_id_14" {
  command = plan
  variables {
    zone_id = ""
  }
  expect_failures = [var.zone_id]
}

run "reject_repeated_third_label" {
  command = plan
  variables {
    labels = ["example-one", "example-two", "example-one"]
  }
  expect_failures = [var.labels]
}

run "reject_empty_label" {
  command = plan
  variables {
    labels = ["", "example-two"]
  }
  expect_failures = [var.labels]
}

run "reject_leading_hyphen" {
  command = plan
  variables {
    labels = ["-one", "example-two"]
  }
  expect_failures = [var.labels]
}

run "reject_long_label" {
  command = plan
  variables {
    labels = ["aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "example-two"]
  }
  expect_failures = [var.labels]
}

run "reject_link_local" {
  command = plan
  variables {
    address = "169.254.31.1"
  }
  expect_failures = [var.address]
}

run "reject_cgnat" {
  command = plan
  variables {
    address = "100.64.1.3"
  }
  expect_failures = [var.address]
}

run "reject_unspecified" {
  command = plan
  variables {
    address = "0.0.0.0"
  }
  expect_failures = [var.address]
}

run "reject_ipv6_mapped" {
  command = plan
  variables {
    address = "::ffff:192.168.0.2"
  }
  expect_failures = [var.address]
}
