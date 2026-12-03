"""`python -m openqdata.fred <Client.method> --params '{...}'`: run a client method from the command line."""
from openqdata.cli import run_module
from openqdata.fred import client

run_module(vars(client))
