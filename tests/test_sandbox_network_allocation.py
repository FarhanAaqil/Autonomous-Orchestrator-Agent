"""Dynamic app addresses must never claim sandbox firewall endpoints."""
import ipaddress
from pathlib import Path
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("path", ["docker-compose.yml", "docker/browser_sandbox/docker-compose.sandbox.yml"])
def test_dynamic_network_range_excludes_fixed_sandbox_addresses(path):
    config = yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))
    network = config["networks"]["isolated"]["ipam"]["config"][0]
    dynamic = ipaddress.ip_network(network["ip_range"])
    assert dynamic.subnet_of(ipaddress.ip_network(network["subnet"]))
    sandbox = yaml.safe_load((ROOT / "docker/browser_sandbox/docker-compose.sandbox.yml").read_text(encoding="utf-8"))
    for service in ("browser_sandbox", "read_gateway"):
        fixed = ipaddress.ip_address(sandbox["services"][service]["networks"]["isolated"]["ipv4_address"])
        assert fixed not in dynamic
