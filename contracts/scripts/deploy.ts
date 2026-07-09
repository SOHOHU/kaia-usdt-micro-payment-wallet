import { ethers } from "hardhat";

async function main() {
  const usdtAddress = process.env.USDT_CONTRACT_ADDRESS;
  const feeTreasury = process.env.FEE_TREASURY_ADDRESS;
  const maxFeeBps = Number(process.env.ESCROW_MAX_FEE_BPS || "100");

  if (!usdtAddress) {
    throw new Error("USDT_CONTRACT_ADDRESS is required");
  }
  if (!feeTreasury) {
    throw new Error("FEE_TREASURY_ADDRESS is required");
  }

  const Escrow = await ethers.getContractFactory("KaiaUsdtEscrow");
  const escrow = await Escrow.deploy(usdtAddress, feeTreasury, maxFeeBps);
  await escrow.waitForDeployment();

  console.log("KaiaUsdtEscrow deployed to:", await escrow.getAddress());
  console.log("USDT:", usdtAddress);
  console.log("Fee treasury:", feeTreasury);
  console.log("Max fee bps:", maxFeeBps);
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
