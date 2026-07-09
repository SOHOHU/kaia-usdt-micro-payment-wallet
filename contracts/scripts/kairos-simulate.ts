import { ethers } from "hardhat";

const USDT_DECIMALS = 6;
const DEFAULT_KAIROS_USDT = "0xd077a400968890eacc75cdc901f0356c943e4fdb";

function usdt(value: string) {
  return ethers.parseUnits(value, USDT_DECIMALS);
}

async function main() {
  const [deployer] = await ethers.getSigners();
  const provider = ethers.provider;
  const action = process.env.SIM_ACTION || "fund-release";
  if (!["fund", "release", "fund-release"].includes(action)) {
    throw new Error("SIM_ACTION must be fund, release, or fund-release");
  }
  const usdtAddress = process.env.USDT_CONTRACT_ADDRESS || DEFAULT_KAIROS_USDT;
  const receiver =
    process.env.SIM_RECEIVER_ADDRESS || "0x2000000000000000000000000000000000000002";
  const amount = usdt(process.env.SIM_AMOUNT_USDT || "1.00");
  const quotedFee = usdt(process.env.SIM_FEE_USDT || "0.0032");
  const feeTreasury = process.env.FEE_TREASURY_ADDRESS || deployer.address;
  const existingEscrow = process.env.ESCROW_CONTRACT_ADDRESS;
  const requiresFunding = action === "fund" || action === "fund-release";
  const requiresRelease = action === "release" || action === "fund-release";
  const flow = Number(process.env.SIM_FLOW || "1");
  const autoRelease = (process.env.SIM_AUTO_RELEASE || "false").toLowerCase() === "true";

  const usdtContract = (await ethers.getContractAt("MockUSDT", usdtAddress)) as any;
  const payerBefore = await usdtContract.balanceOf(deployer.address);
  if (requiresFunding && payerBefore < amount + quotedFee) {
    throw new Error(
      `insufficient USDT: need ${ethers.formatUnits(amount + quotedFee, USDT_DECIMALS)}, have ${ethers.formatUnits(payerBefore, USDT_DECIMALS)}`
    );
  }

  const Escrow = await ethers.getContractFactory("KaiaUsdtEscrow");
  if (action === "release" && !existingEscrow) {
    throw new Error("ESCROW_CONTRACT_ADDRESS is required for SIM_ACTION=release");
  }
  const escrow = ((
    existingEscrow && existingEscrow !== "0x0000000000000000000000000000000000000000"
      ? Escrow.attach(existingEscrow)
      : await Escrow.deploy(usdtAddress, feeTreasury, 100)
  ) as any);
  if ("waitForDeployment" in escrow) {
    await escrow.waitForDeployment();
  }
  const escrowAddress = await escrow.getAddress();

  const latest = await provider.getBlock("latest");
  const expiresAt = BigInt(
    process.env.SIM_EXPIRES_AT ||
      ((latest?.timestamp || Math.floor(Date.now() / 1000)) + 3600).toString()
  );
  const paymentId =
    process.env.SIM_PAYMENT_ID_BYTES32 ||
    ethers.id(`kairos-real-sim:${deployer.address}:${Date.now()}`);
  const memoHash =
    process.env.SIM_MEMO_HASH ||
    ethers.id(process.env.SIM_MEMO_TEXT || "Kaia wallet real Kairos simulation");

  let fundReceipt: any = null;
  if (requiresFunding) {
    const allowed = await escrow.receiverAllowlist(receiver);
    if (!allowed) {
      const allowTx = await escrow.setReceiverAllowed(receiver, true);
      await allowTx.wait();
    }

    const approveTx = await usdtContract.approve(escrowAddress, amount + quotedFee);
    await approveTx.wait();

    const fundTx = await escrow.createPayment(
      paymentId,
      receiver,
      amount,
      quotedFee,
      expiresAt,
      memoHash,
      flow,
      autoRelease
    );
    fundReceipt = await fundTx.wait();
  }

  let releaseReceipt: any = null;
  if (requiresRelease && !(requiresFunding && (autoRelease || flow === 0))) {
    const releaseTx = await escrow.releasePayment(paymentId);
    releaseReceipt = await releaseTx.wait();
  }

  const payerAfter = await usdtContract.balanceOf(deployer.address);
  const receiverAfter = await usdtContract.balanceOf(receiver);
  const treasuryAfter = await usdtContract.balanceOf(feeTreasury);
  const kaiaAfter = await provider.getBalance(deployer.address);

  console.log(
    JSON.stringify(
      {
        network: "kairos",
        action,
        deployer: deployer.address,
        usdt: usdtAddress,
        escrow: escrowAddress,
        receiver,
        feeTreasury,
        paymentId,
        expiresAt: expiresAt.toString(),
        memoHash,
        flow,
        autoRelease,
        amountUsdt: ethers.formatUnits(amount, USDT_DECIMALS),
        quotedFeeUsdt: ethers.formatUnits(quotedFee, USDT_DECIMALS),
        fundTx: fundReceipt?.hash,
        releaseTx: releaseReceipt?.hash,
        payerUsdtBefore: ethers.formatUnits(payerBefore, USDT_DECIMALS),
        payerUsdtAfter: ethers.formatUnits(payerAfter, USDT_DECIMALS),
        receiverUsdtAfter: ethers.formatUnits(receiverAfter, USDT_DECIMALS),
        treasuryUsdtAfter: ethers.formatUnits(treasuryAfter, USDT_DECIMALS),
        deployerKaiaAfter: ethers.formatEther(kaiaAfter)
      },
      null,
      2
    )
  );
}

main().catch((error) => {
  console.error(error.message || error);
  process.exitCode = 1;
});
