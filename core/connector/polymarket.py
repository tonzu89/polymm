import logging

from py_clob_client.client import ClobClient
from py_clob_client.clob_types import ApiCreds, AssetType, BalanceAllowanceParams

from config.settings import (
    FUNDER_ADDRESS,
    MARKET_ID,
    POLYMARKET_KEY,
    POLYMARKET_PASSPHRASE,
    POLYMARKET_SECRET,
    PRIVATE_KEY,
    RPC_URL,
    SIGNATURE_TYPE,
)

logger = logging.getLogger(__name__)

PLACEHOLDER_VALUES = {
    "",
    "your_api_key_here",
    "your_api_secret_here",
    "your_api_passphrase_here",
}

POLYGON_CHAIN_ID = 137
MAX_UINT256 = (1 << 256) - 1

# Official Polygon addresses from Polymarket's py-clob-client documentation.
USDC_TOKEN_ADDRESS = "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174"
CONDITIONAL_TOKENS_ADDRESS = "0x4D97DCd97eC945f40cF65F87097ACe5EA0476045"
ALLOWANCE_SPENDERS = (
    "0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E",
    "0xC5d563A36AE78145C45a50134d48A1215220f80a",
    "0xd91E80cF2E7be2e162c6513ceD06f1dD0dA35296",
)

ERC20_ALLOWANCE_ABI = [
    {
        "constant": False,
        "inputs": [
            {"name": "_spender", "type": "address"},
            {"name": "_value", "type": "uint256"},
        ],
        "name": "approve",
        "outputs": [{"name": "", "type": "bool"}],
        "payable": False,
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "constant": True,
        "inputs": [
            {"name": "_owner", "type": "address"},
            {"name": "_spender", "type": "address"},
        ],
        "name": "allowance",
        "outputs": [{"name": "", "type": "uint256"}],
        "payable": False,
        "stateMutability": "view",
        "type": "function",
    },
]

ERC1155_APPROVAL_ABI = [
    {
        "inputs": [
            {"internalType": "address", "name": "operator", "type": "address"},
            {"internalType": "bool", "name": "approved", "type": "bool"},
        ],
        "name": "setApprovalForAll",
        "outputs": [],
        "stateMutability": "nonpayable",
        "type": "function",
    },
    {
        "inputs": [
            {"internalType": "address", "name": "account", "type": "address"},
            {"internalType": "address", "name": "operator", "type": "address"},
        ],
        "name": "isApprovedForAll",
        "outputs": [{"internalType": "bool", "name": "", "type": "bool"}],
        "stateMutability": "view",
        "type": "function",
    },
]


def _inject_polygon_middleware(web3_instance):
    try:
        from web3.middleware import ExtraDataToPOAMiddleware

        web3_instance.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
        return
    except (ImportError, ValueError):
        pass

    try:
        from web3.middleware import geth_poa_middleware

        web3_instance.middleware_onion.inject(geth_poa_middleware, layer=0)
    except (ImportError, ValueError):
        pass


def _build_transaction(contract_fn, owner_address: str, nonce: int, gas_price: int):
    build_tx = (
        contract_fn.build_transaction
        if hasattr(contract_fn, "build_transaction")
        else contract_fn.buildTransaction
    )
    estimate_gas = (
        contract_fn.estimate_gas
        if hasattr(contract_fn, "estimate_gas")
        else contract_fn.estimateGas
    )

    transaction = build_tx(
        {
            "chainId": POLYGON_CHAIN_ID,
            "from": owner_address,
            "nonce": nonce,
            "gasPrice": gas_price,
        }
    )

    if "gas" not in transaction:
        estimated_gas = estimate_gas({"from": owner_address})
        transaction["gas"] = max(int(estimated_gas * 1.2), estimated_gas)

    return transaction


def _signed_raw_transaction(signed_transaction):
    if hasattr(signed_transaction, "raw_transaction"):
        return signed_transaction.raw_transaction
    return signed_transaction.rawTransaction


class PolymarketConnector:
    def __init__(self):
        funder_address = FUNDER_ADDRESS.strip() if FUNDER_ADDRESS else None
        self.client = ClobClient(
            "https://clob.polymarket.com",
            key=PRIVATE_KEY,
            chain_id=POLYGON_CHAIN_ID,
            signature_type=SIGNATURE_TYPE,
            funder=funder_address,
        )

        has_explicit_api_creds = all(
            value and value not in PLACEHOLDER_VALUES
            for value in (
                POLYMARKET_KEY,
                POLYMARKET_SECRET,
                POLYMARKET_PASSPHRASE,
            )
        )

        if has_explicit_api_creds:
            creds = ApiCreds(
                api_key=POLYMARKET_KEY,
                api_secret=POLYMARKET_SECRET,
                api_passphrase=POLYMARKET_PASSPHRASE,
            )
            self.client.set_api_creds(creds)
            logger.info("Using provided Polymarket API keys.")
        elif PRIVATE_KEY:
            logger.info("Deriving Polymarket API keys from Private Key...")
            creds = self.client.create_or_derive_api_creds()
            self.client.set_api_creds(creds)
            logger.info("API keys derived successfully. API Key: %s", creds.api_key)
        else:
            logger.error("No API keys or Private Key provided for authentication.")

    def connect(self):
        pass

    def get_balance(self):
        pass

    def update_allowances(self):
        try:
            logger.info("Checking and updating allowances for Polymarket contracts...")

            if not RPC_URL:
                logger.error(
                    "RPC_URL is not configured, cannot send allowance transactions."
                )
                return False

            if not PRIVATE_KEY:
                logger.error(
                    "PRIVATE_KEY is not configured, cannot sign allowance transactions."
                )
                return False

            try:
                from web3 import Web3
            except ImportError:
                logger.error(
                    "web3 is not installed. Install project dependencies again to enable allowance updates."
                )
                return False

            web3 = Web3(Web3.HTTPProvider(RPC_URL))
            _inject_polygon_middleware(web3)

            if not web3.is_connected():
                logger.error("Failed to connect to Polygon RPC. Check RPC_URL and try again.")
                return False

            owner_address = Web3.to_checksum_address(
                web3.eth.account.from_key(PRIVATE_KEY).address
            )

            if FUNDER_ADDRESS:
                configured_funder = Web3.to_checksum_address(FUNDER_ADDRESS.strip())
                if configured_funder != owner_address:
                    logger.warning(
                        "FUNDER_ADDRESS (%s) differs from the private key address (%s). "
                        "Allowance transactions will be sent from the private key address.",
                        configured_funder,
                        owner_address,
                    )

            usdc_contract = web3.eth.contract(
                address=Web3.to_checksum_address(USDC_TOKEN_ADDRESS),
                abi=ERC20_ALLOWANCE_ABI,
            )
            conditional_tokens_contract = web3.eth.contract(
                address=Web3.to_checksum_address(CONDITIONAL_TOKENS_ADDRESS),
                abi=ERC1155_APPROVAL_ABI,
            )

            nonce = web3.eth.get_transaction_count(owner_address, "pending")
            gas_price = web3.eth.gas_price
            transactions_submitted = 0

            for spender in ALLOWANCE_SPENDERS:
                spender_address = Web3.to_checksum_address(spender)
                current_allowance = usdc_contract.functions.allowance(
                    owner_address,
                    spender_address,
                ).call()

                if current_allowance < MAX_UINT256:
                    logger.info("Submitting USDC approval for %s...", spender_address)
                    approve_tx = _build_transaction(
                        usdc_contract.functions.approve(spender_address, MAX_UINT256),
                        owner_address,
                        nonce,
                        gas_price,
                    )
                    signed_approve_tx = web3.eth.account.sign_transaction(
                        approve_tx,
                        private_key=PRIVATE_KEY,
                    )
                    approve_tx_hash = web3.eth.send_raw_transaction(
                        _signed_raw_transaction(signed_approve_tx)
                    )
                    web3.eth.wait_for_transaction_receipt(approve_tx_hash, timeout=600)
                    nonce += 1
                    transactions_submitted += 1
                else:
                    logger.info("USDC approval already present for %s.", spender_address)

                approved_for_all = conditional_tokens_contract.functions.isApprovedForAll(
                    owner_address,
                    spender_address,
                ).call()

                if not approved_for_all:
                    logger.info(
                        "Submitting Conditional Tokens approval for %s...",
                        spender_address,
                    )
                    approve_all_tx = _build_transaction(
                        conditional_tokens_contract.functions.setApprovalForAll(
                            spender_address,
                            True,
                        ),
                        owner_address,
                        nonce,
                        gas_price,
                    )
                    signed_approve_all_tx = web3.eth.account.sign_transaction(
                        approve_all_tx,
                        private_key=PRIVATE_KEY,
                    )
                    approve_all_tx_hash = web3.eth.send_raw_transaction(
                        _signed_raw_transaction(signed_approve_all_tx)
                    )
                    web3.eth.wait_for_transaction_receipt(
                        approve_all_tx_hash,
                        timeout=600,
                    )
                    nonce += 1
                    transactions_submitted += 1
                else:
                    logger.info(
                        "Conditional Tokens approval already present for %s.",
                        spender_address,
                    )

            try:
                self.client.update_balance_allowance(
                    BalanceAllowanceParams(asset_type=AssetType.COLLATERAL)
                )
                logger.info("Refreshed CLOB collateral balance/allowance cache.")
            except Exception as cache_error:
                logger.warning(
                    "Could not refresh CLOB collateral allowance cache: %s",
                    cache_error,
                )

            if MARKET_ID:
                market_token_id = MARKET_ID.strip()
                try:
                    self.client.update_balance_allowance(
                        BalanceAllowanceParams(
                            asset_type=AssetType.CONDITIONAL,
                            token_id=market_token_id,
                        )
                    )
                    logger.info(
                        "Refreshed CLOB conditional-token allowance cache for %s.",
                        market_token_id,
                    )
                except Exception as cache_error:
                    logger.warning(
                        "Could not refresh CLOB conditional allowance cache for %s: %s",
                        market_token_id,
                        cache_error,
                    )

            if transactions_submitted:
                logger.info(
                    "Allowance setup completed. Submitted %s on-chain approval transactions.",
                    transactions_submitted,
                )
            else:
                logger.info("All required Polymarket allowances are already configured.")

            return True
        except Exception as e:
            logger.error("Error updating allowances: %s", e)
            return False
