"""
@date        2026-07-05
@area        scripts
@reason      Derivar (o crear) las API keys L2 del CLOB de Polymarket a partir de la wallet
@summary     Corre 100% local — la clave privada nunca se envía a ningún servidor de DataAxis,
             solo se usa para firmar localmente una petición de autenticación L1 ante Polymarket.
@author      DataAxis
"""
import getpass

from py_clob_client.client import ClobClient

CLOB_API = "https://clob.polymarket.com"
CHAIN_ID = 137  # Polygon


def main() -> None:
    private_key = getpass.getpass("Clave privada de tu wallet (no se muestra en pantalla): ").strip()

    client = ClobClient(CLOB_API, chain_id=CHAIN_ID, key=private_key)
    creds = client.create_or_derive_api_creds()

    print("\nGuardá esto — DataAxis los pide al crear el conector de Polymarket:")
    print(f"  Wallet address (account_id) : {client.get_address()}")
    print(f"  API Key                     : {creds.api_key}")
    print(f"  API Secret                  : {creds.api_secret}")
    print(f"  API Passphrase              : {creds.api_passphrase}")
    print("\nAgregá la clave privada a tu .env de DataAxis (NUNCA va a la base de datos):")
    print("  POLYMARKET_PRIVATE_KEY=<tu clave privada>")


if __name__ == "__main__":
    main()
