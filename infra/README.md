# Running Crow

Everything runs from `compose.yaml` at the repository root: PostgreSQL 16, Redis 7, the API
(which also runs the background workers and the agents), stand-ins for the payment sources,
and Caddy serving the console and forwarding `/api` to the API.

## On a laptop

Needs Docker with Compose.

```sh
cp .env.example .env            # fill in the passwords and the token secret
docker compose up -d --build    # first build takes a few minutes
./infra/seed.sh                 # demo accounts and the demo complaint
```

Open <http://localhost> and sign in as `officer@kestrelpay.example` with
`CROW_DEMO_PASSWORD`. The other demo accounts are `senior@`, `compliance@` and `admin@` at the
same domain.

To load simulated traffic on top, from two days ago so that the cases are still open and show
up in the analytics:

```sh
docker compose exec api crow-sim run --seed 7 --n 300 --out /tmp/sim-runs \
  --start "$(docker compose exec -T api date -d '2 days ago' +%F)"
```

Events and complaints are only accepted inside the Docker network. Caddy refuses them from
outside, because they are not signed yet.

Useful commands:

| Command | What it does |
| --- | --- |
| `docker compose ps` | Shows each service and its health |
| `docker compose logs -f api` | Follows the API's log |
| `docker compose down` | Stops everything; data stays in the volumes |
| `docker compose down -v` | Stops everything and deletes all data |

## On the OCI Always Free VM

1. Create an Ampere A1 instance (Ubuntu 24.04, 2 OCPUs, 12 GB is plenty) with a public IP.
2. In its subnet's security list, allow ingress on TCP 80 and 443 from `0.0.0.0/0`.
3. On the VM, open the same ports in the host firewall, which Oracle's Ubuntu image closes:

   ```sh
   sudo iptables -I INPUT 6 -p tcp -m multiport --dports 80,443 -j ACCEPT
   sudo netfilter-persistent save
   ```

4. Install Docker:

   ```sh
   curl -fsSL https://get.docker.com | sudo sh
   sudo usermod -aG docker "$USER" && newgrp docker
   ```

5. Point a domain at the VM's IP with an A record. Without one, `<ip>.sslip.io` resolves to
   the IP and works with Let's Encrypt.
6. Clone the repository, which is private and so needs a read-only deploy key, then in `.env` set `CROW_SITE_ADDRESS` to that domain:

   ```sh
   git clone git@github.com:ahmadmustafa02/crow.git && cd crow
   cp .env.example .env && nano .env
   docker compose up -d --build
   ./infra/seed.sh
   ```

Caddy obtains the HTTPS certificate on the first request and renews it by itself.

To update the deployment to the latest `main`:

```sh
git pull && docker compose up -d --build
```

Migrations run each time the API starts.

## Not done yet

Automatic deploys on merge, backups and their restore test, and monitoring. Until then,
deploy by hand as above.
