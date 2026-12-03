"""`python -m openqdata.yahoo <Client.method> --params '{...}'`: run a client method from the command line."""
from openqdata.cli import run_module
from openqdata.yahoo import client

run_module(vars(client))
