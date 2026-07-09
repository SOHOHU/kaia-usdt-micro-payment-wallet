import "@nomicfoundation/hardhat-ethers";
import "@nomicfoundation/hardhat-chai-matchers";
import "@nomicfoundation/hardhat-verify";
import "dotenv/config";
import { HardhatUserConfig } from "hardhat/config";

const privateKey = process.env.DEPLOYER_PRIVATE_KEY || "";
const normalizedPrivateKey = privateKey
  ? privateKey.startsWith("0x")
    ? privateKey
    : `0x${privateKey}`
  : "";

const config: HardhatUserConfig = {
  solidity: {
    version: "0.8.24",
    settings: {
      optimizer: {
        enabled: true,
        runs: 200
      }
    }
  },
  networks: {
    hardhat: {
      chainId: 31337
    },
    kairos: {
      url: process.env.KAIA_RPC_URL || "https://public-en-kairos.node.kaia.io",
      chainId: Number(process.env.KAIA_CHAIN_ID || 1001),
      accounts: normalizedPrivateKey ? [normalizedPrivateKey] : []
    },
    kaia: {
      url: process.env.KAIA_MAINNET_RPC_URL || "https://public-en.node.kaia.io",
      chainId: 8217,
      accounts: normalizedPrivateKey ? [normalizedPrivateKey] : []
    }
  },
  etherscan: {
    apiKey: {
      kaia: "unnecessary",
      kairos: "unnecessary"
    },
    customChains: [
      {
        network: "kaia",
        chainId: 8217,
        urls: {
          apiURL: "https://mainnet-api.kaiascan.io/hardhat-verify",
          browserURL: "https://kaiascan.io"
        }
      },
      {
        network: "kairos",
        chainId: 1001,
        urls: {
          apiURL: "https://kairos-api.kaiascan.io/hardhat-verify",
          browserURL: "https://kairos.kaiascan.io"
        }
      }
    ]
  }
};

export default config;
