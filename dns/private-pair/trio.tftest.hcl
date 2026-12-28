mock_provider "cloudflare" {}

variables {
  zone_id     = "11111111111111111111111111111111"
  labels      = ["example-first", "example-second"]
  third_label = "example-third"
  address     = "192.168.250.12"
}

run "dns_only_trio" {
  command = plan
  assert {
    condition = toset(keys(cloudflare_dns_record.private_pair)) == toset(concat(var.labels, [var.third_label])) && alltrue([
      for label, record in cloudflare_dns_record.private_pair :
      record.name == "${label}.ashleyhollis.com" && record.type == "A" &&
      record.content == var.address && record.proxied == false &&
      record.ttl == 300 && record.zone_id == var.zone_id
    ])
    error_message = "Expected only three literal names pointing to one private address; existing keys must not move."
  }
}

run "no_implicit_third" {
  command = plan
  variables {
    third_label = null
  }
  assert {
    condition     = toset(keys(cloudflare_dns_record.private_pair)) == toset(var.labels)
    error_message = "Explicit null must retain just the existing pair."
  }
}

run "no_collapsed_set" {
  command = plan
  variables {
    third_label = "example-second"
  }
  expect_failures = [cloudflare_dns_record.private_pair]
}

run "no_wildcard" {
  command = plan
  variables {
    third_label = "*"
  }
  expect_failures = [var.third_label]
}

run "no_nested_name" {
  command = plan
  variables {
    third_label = "example.nested"
  }
  expect_failures = [var.third_label]
}

run "no_blank" {
  command = plan
  variables {
    third_label = ""
  }
  expect_failures = [var.third_label]
}

run "still_private" {
  command = plan
  variables {
    address = "203.0.113.5"
  }
  expect_failures = [var.address]
}
