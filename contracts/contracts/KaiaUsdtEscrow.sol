// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

import {Ownable} from "@openzeppelin/contracts/access/Ownable.sol";
import {Ownable2Step} from "@openzeppelin/contracts/access/Ownable2Step.sol";
import {Pausable} from "@openzeppelin/contracts/utils/Pausable.sol";
import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {IERC20} from "@openzeppelin/contracts/token/ERC20/IERC20.sol";
import {SafeERC20} from "@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol";

contract KaiaUsdtEscrow is Ownable2Step, Pausable, ReentrancyGuard {
    using SafeERC20 for IERC20;

    enum Flow {
        QR,
        LINK,
        REMITTANCE
    }

    enum Status {
        NONE,
        FUNDED,
        RELEASED,
        REFUNDED
    }

    struct Payment {
        address payer;
        address receiver;
        uint128 amount;
        uint128 fee;
        uint64 expiresAt;
        bytes32 memoHash;
        Flow flow;
        Status status;
    }

    uint16 public constant MAX_FEE_BPS = 100;

    IERC20 public immutable usdt;
    address public feeTreasury;
    uint16 public maxFeeBps;

    mapping(address => bool) public receiverAllowlist;
    mapping(bytes32 => Payment) public payments;

    event FeeConfigUpdated(address indexed feeTreasury, uint16 maxFeeBps);
    event ReceiverAllowlistUpdated(address indexed receiver, bool allowed);
    event PaymentFunded(
        bytes32 indexed paymentId,
        address indexed payer,
        address indexed receiver,
        uint256 amount,
        uint256 fee,
        Flow flow
    );
    event PaymentReleased(bytes32 indexed paymentId, address indexed receiver, uint256 amount, uint256 fee);
    event PaymentRefunded(bytes32 indexed paymentId, address indexed payer, uint256 totalRefund);

    constructor(IERC20 usdt_, address feeTreasury_, uint16 maxFeeBps_) Ownable(msg.sender) {
        require(address(usdt_) != address(0), "zero token");
        require(feeTreasury_ != address(0), "zero treasury");
        require(maxFeeBps_ <= MAX_FEE_BPS, "fee too high");
        usdt = usdt_;
        feeTreasury = feeTreasury_;
        maxFeeBps = maxFeeBps_;
        emit FeeConfigUpdated(feeTreasury_, maxFeeBps_);
    }

    function setPaused(bool paused_) external onlyOwner {
        if (paused_) {
            _pause();
        } else {
            _unpause();
        }
    }

    function setFeeConfig(address feeTreasury_, uint16 maxFeeBps_) external onlyOwner {
        require(feeTreasury_ != address(0), "zero treasury");
        require(maxFeeBps_ <= MAX_FEE_BPS, "fee too high");
        feeTreasury = feeTreasury_;
        maxFeeBps = maxFeeBps_;
        emit FeeConfigUpdated(feeTreasury_, maxFeeBps_);
    }

    function setReceiverAllowed(address receiver, bool allowed) external onlyOwner {
        require(receiver != address(0), "zero receiver");
        receiverAllowlist[receiver] = allowed;
        emit ReceiverAllowlistUpdated(receiver, allowed);
    }

    function maxFeeFor(uint256 amount) public view returns (uint256) {
        return (amount * maxFeeBps) / 10_000;
    }

    function createPayment(
        bytes32 paymentId,
        address receiver,
        uint256 amount,
        uint256 quotedFee,
        uint64 expiresAt,
        bytes32 memoHash,
        Flow flow,
        bool autoRelease
    ) external nonReentrant whenNotPaused returns (uint256 fee) {
        require(paymentId != bytes32(0), "zero payment id");
        require(payments[paymentId].status == Status.NONE, "payment exists");
        require(receiverAllowlist[receiver], "receiver blocked");
        require(amount > 0, "zero amount");
        require(expiresAt > block.timestamp, "bad expiry");
        require(amount <= type(uint128).max, "amount too large");

        require(quotedFee <= maxFeeFor(amount), "fee too high");
        fee = quotedFee;
        require(fee <= type(uint128).max, "fee too large");
        _safeTransferFrom(msg.sender, address(this), amount + fee);

        payments[paymentId] = Payment({
            payer: msg.sender,
            receiver: receiver,
            amount: uint128(amount),
            fee: uint128(fee),
            expiresAt: expiresAt,
            memoHash: memoHash,
            flow: flow,
            status: Status.FUNDED
        });

        emit PaymentFunded(paymentId, msg.sender, receiver, amount, fee, flow);

        if (autoRelease || flow == Flow.QR) {
            _release(paymentId);
        }
    }

    function releasePayment(bytes32 paymentId) external nonReentrant {
        Payment storage payment = payments[paymentId];
        require(payment.status == Status.FUNDED, "not funded");
        require(block.timestamp < payment.expiresAt, "expired");
        require(msg.sender == owner() || msg.sender == payment.receiver, "not releaser");
        _release(paymentId);
    }

    function refundExpired(bytes32 paymentId) external nonReentrant {
        Payment storage payment = payments[paymentId];
        require(payment.status == Status.FUNDED, "not funded");
        require(block.timestamp >= payment.expiresAt, "not expired");
        _refund(paymentId);
    }

    function ownerRefund(bytes32 paymentId) external onlyOwner nonReentrant {
        Payment storage payment = payments[paymentId];
        require(payment.status == Status.FUNDED, "not funded");
        _refund(paymentId);
    }

    function _release(bytes32 paymentId) internal {
        Payment storage payment = payments[paymentId];
        require(payment.status == Status.FUNDED, "not funded");
        payment.status = Status.RELEASED;
        _safeTransfer(payment.receiver, payment.amount);
        if (payment.fee > 0) {
            _safeTransfer(feeTreasury, payment.fee);
        }
        emit PaymentReleased(paymentId, payment.receiver, payment.amount, payment.fee);
    }

    function _refund(bytes32 paymentId) internal {
        Payment storage payment = payments[paymentId];
        uint256 totalRefund = uint256(payment.amount) + uint256(payment.fee);
        payment.status = Status.REFUNDED;
        _safeTransfer(payment.payer, totalRefund);
        emit PaymentRefunded(paymentId, payment.payer, totalRefund);
    }

    function _safeTransfer(address to, uint256 amount) internal {
        usdt.safeTransfer(to, amount);
    }

    function _safeTransferFrom(address from, address to, uint256 amount) internal {
        usdt.safeTransferFrom(from, to, amount);
    }
}
