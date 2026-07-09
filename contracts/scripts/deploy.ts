import { mkdirSync, writeFileSync } from "fs";
import path from "path";
import { ethers } from "hardhat";
import { network } from "hardhat";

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
  const escrow = (await Escrow.deploy(usdtAddress, feeTreasury, maxFeeBps)) as any;
  await escrow.waitForDeployment();
  const escrowAddress = await escrow.getAddress();
  const deploymentTx = escrow.deploymentTransaction();
  const confirmations = Number(process.env.DEPLOY_CONFIRMATIONS || "2");
  const receipt = deploymentTx ? await deploymentTx.wait(confirmations) : null;
  const chain = await ethers.provider.getNetwork();
  const manifest = {
    contract: "KaiaUsdtEscrow",
    address: escrowAddress,
    network: network.name,
    chainId: chain.chainId.toString(),
    deploymentTx: deploymentTx?.hash,
    deploymentBlock: receipt?.blockNumber,
    confirmations,
    constructorArgs: [usdtAddress, feeTreasury, maxFeeBps],
    usdt: usdtAddress,
    feeTreasury,
    maxFeeBps,
    deployedAt: new Date().toISOString()
  };
  const deploymentsDir = path.join(process.cwd(), "deployments");
  mkdirSync(deploymentsDir, { recursive: true });
  const manifestPath = path.join(deploymentsDir, `${network.name}-${escrowAddress}.json`);
  writeFileSync(manifestPath, `${JSON.stringify(manifest, null, 2)}\n`);

  console.log("KaiaUsdtEscrow deployed to:", escrowAddress);
  console.log("USDT:", usdtAddress);
  console.log("Fee treasury:", feeTreasury);
  console.log("Max fee bps:", maxFeeBps);
  console.log("Deployment manifest:", manifestPath);
  console.log(
    "Verify:",
    `hardhat verify --network ${network.name} ${escrowAddress} ${usdtAddress} ${feeTreasury} ${maxFeeBps}`
  );
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
