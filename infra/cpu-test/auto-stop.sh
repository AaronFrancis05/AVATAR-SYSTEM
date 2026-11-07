#cloud-boothook
#!/bin/bash
# Runs on every boot, so a forgotten test server stops itself after 2 hours.
shutdown -h +120
