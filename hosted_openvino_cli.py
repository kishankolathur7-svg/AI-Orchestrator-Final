"""Load only operator-owned OpenVINO and remote GPU options, then run the existing hosted CLI."""
import argparse
import os
from nexus.providers import read_env
from nexus.hosted_openvino import ENV_KEYS
from nexus.hosted_remote import ENV_KEYS as REMOTE_ENV_KEYS

if __name__=="__main__":
    parser=argparse.ArgumentParser(add_help=False)
    parser.add_argument("--env-file",default=".env.production")
    args,_=parser.parse_known_args()
    values=read_env(args.env_file)
    for key in ENV_KEYS+REMOTE_ENV_KEYS:
        if key in values:os.environ.setdefault(key,values[key])
    from hosted_cli import main
    main()
