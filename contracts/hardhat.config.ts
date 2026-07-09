import "@nomicfoundation/hardhat-ethers";
import "@nomicfoundation/hardhat-chai-matchers";
import "dotenv/config";
import { HardhatUserConfig } from "hardhat/config";

const privateKey = process.env.DEPLOYER_PRIVATE_KEY || "";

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
      accounts: privateKey ? [privateKey] : []
    }
  }
};

export default config;
