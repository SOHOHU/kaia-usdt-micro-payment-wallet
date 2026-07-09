import { expect } from "chai";
import { ethers, network } from "hardhat";

const usdt = (value: string) => ethers.parseUnits(value, 6);

describe("KaiaUsdtEscrow", function () {
  async function deployFixture() {
    const [owner, payer, receiver, treasury, blockedReceiver] = await ethers.getSigners();
    const MockUSDT = await ethers.getContractFactory("MockUSDT");
    const token = (await MockUSDT.deploy()) as any;
    await token.waitForDeployment();

    const Escrow = await ethers.getContractFactory("KaiaUsdtEscrow");
    const escrow = (await Escrow.deploy(await token.getAddress(), treasury.address, 100)) as any;
    await escrow.waitForDeployment();

    await token.mint(payer.address, usdt("1000"));
    await escrow.setReceiverAllowed(receiver.address, true);
    await token.connect(payer).approve(await escrow.getAddress(), usdt("1000"));

    return { owner, payer, receiver, treasury, blockedReceiver, token, escrow };
  }

  it("funds and releases a payment-link escrow", async function () {
    const { payer, receiver, treasury, token, escrow } = await deployFixture();
    const paymentId = ethers.id("link-payment-1");
    const amount = usdt("100");
    const fee = usdt("0.32");
    const latest = await ethers.provider.getBlock("latest");
    const expiresAt = BigInt((latest?.timestamp || 0) + 3600);

    await expect(
      escrow
        .connect(payer)
        .createPayment(paymentId, receiver.address, amount, usdt("0.32"), expiresAt, ethers.id("memo"), 1, false)
    )
      .to.emit(escrow, "PaymentFunded")
      .withArgs(paymentId, payer.address, receiver.address, amount, fee, 1);

    await expect(escrow.connect(receiver).releasePayment(paymentId))
      .to.emit(escrow, "PaymentReleased")
      .withArgs(paymentId, receiver.address, amount, fee);

    expect(await token.balanceOf(receiver.address)).to.equal(amount);
    expect(await token.balanceOf(treasury.address)).to.equal(fee);
    const payment = await escrow.payments(paymentId);
    expect(payment.status).to.equal(2);
  });

  it("auto releases QR payments", async function () {
    const { payer, receiver, treasury, token, escrow } = await deployFixture();
    const paymentId = ethers.id("qr-payment-1");
    const amount = usdt("2.5");
    const fee = usdt("0.0075");
    const latest = await ethers.provider.getBlock("latest");
    const expiresAt = BigInt((latest?.timestamp || 0) + 3600);

    await expect(
      escrow
        .connect(payer)
        .createPayment(paymentId, receiver.address, amount, fee, expiresAt, ethers.ZeroHash, 0, false)
    )
      .to.emit(escrow, "PaymentReleased")
      .withArgs(paymentId, receiver.address, amount, fee);

    expect(await token.balanceOf(receiver.address)).to.equal(amount);
    expect(await token.balanceOf(treasury.address)).to.equal(fee);
  });

  it("blocks receivers outside the allowlist", async function () {
    const { payer, blockedReceiver, escrow } = await deployFixture();
    const latest = await ethers.provider.getBlock("latest");
    const expiresAt = BigInt((latest?.timestamp || 0) + 3600);

    await expect(
      escrow
        .connect(payer)
        .createPayment(ethers.id("blocked"), blockedReceiver.address, usdt("1"), usdt("0.003"), expiresAt, ethers.ZeroHash, 1, false)
    ).to.be.revertedWith("receiver blocked");
  });

  it("refunds funded payments after expiry", async function () {
    const { payer, receiver, token, escrow } = await deployFixture();
    const paymentId = ethers.id("expired-payment-1");
    const amount = usdt("12");
    const fee = usdt("0.036");
    const latest = await ethers.provider.getBlock("latest");
    const expiresAt = BigInt((latest?.timestamp || 0) + 60);

    await escrow
      .connect(payer)
      .createPayment(paymentId, receiver.address, amount, fee, expiresAt, ethers.ZeroHash, 1, false);
    const payerAfterFund = await token.balanceOf(payer.address);

    await network.provider.send("evm_increaseTime", [61]);
    await network.provider.send("evm_mine");

    await expect(escrow.refundExpired(paymentId))
      .to.emit(escrow, "PaymentRefunded")
      .withArgs(paymentId, payer.address, amount + fee);

    expect(await token.balanceOf(payer.address)).to.equal(payerAfterFund + amount + fee);
    const payment = await escrow.payments(paymentId);
    expect(payment.status).to.equal(3);
  });

  it("does not release an expired funded payment", async function () {
    const { payer, receiver, escrow } = await deployFixture();
    const paymentId = ethers.id("expired-release-1");
    const latest = await ethers.provider.getBlock("latest");
    const expiresAt = BigInt((latest?.timestamp || 0) + 30);

    await escrow
      .connect(payer)
      .createPayment(paymentId, receiver.address, usdt("10"), usdt("0.03"), expiresAt, ethers.ZeroHash, 1, false);

    await network.provider.send("evm_increaseTime", [31]);
    await network.provider.send("evm_mine");

    await expect(escrow.connect(receiver).releasePayment(paymentId)).to.be.revertedWith("expired");
  });

  it("rejects quoted fees above the configured maximum", async function () {
    const { payer, receiver, escrow } = await deployFixture();
    const latest = await ethers.provider.getBlock("latest");
    const expiresAt = BigInt((latest?.timestamp || 0) + 3600);

    await expect(
      escrow
        .connect(payer)
        .createPayment(ethers.id("too-much-fee"), receiver.address, usdt("10"), usdt("0.2"), expiresAt, ethers.ZeroHash, 1, false)
    ).to.be.revertedWith("fee too high");
  });
});
