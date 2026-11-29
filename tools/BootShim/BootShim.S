_Head:
	/* Set _Entry address */
	adr		x1, _Payload

	/* Jump to the real code */
	b		_Start

	/* Fake Linux kernel header */

_StackBase:
	/* Text Offset */
	.quad UEFI_BASE

_StackSize:
	/* Image Size: the payload plus this fake kernel header */
	.quad UEFI_SIZE + (_Payload - _Head)

	/* Flags */
	.quad 0

	/* Reserved */
	.quad 0

	/* Reserved */
	.quad 0

	/* Reserved */
	.quad 0

	/* ARM64 Magic */
	.ascii "ARM\x64"

	/* Reserved */
	.long 0

_Start:
#ifdef HAWAII_WDT_DISARM
	/* cboot leaves the AP watchdog clock enabled (androidboot.wdten=e551).
	 * Disable it before copying the FD: unlock WDT_LOCK, clear WDT_CTRL,
	 * acknowledge any sticky pretimeout interrupt in WDT_INT_CLR, then lock
	 * again. cboot prints `hw watchdog int raw status`: 0x8 is the normal
	 * reset-raw bit on every A boot, 0x9 adds INT_RAW bit 0 and makes the
	 * next cboot enter `wdgreboot` ~5.6s after postload. Clearing bit 0 here
	 * breaks that loop. Do not touch AON gates or the reset-raw bit 3; their
	 * T606 bits are unvalidated. x1 (payload pointer) and x2/x3 (copy
	 * scratch) stay untouched. */
	movz	x9, #0x644e, lsl #16
	movz	x10, #0xe551
	str	w10, [x9, #0x20]
	str	wzr, [x9, #0x08]
	movz	x10, #0x1
	str	w10, [x9, #0x0c]
	str	wzr, [x9, #0x20]
	dsb	sy
#endif
#ifdef HAWAII_ESP_COPY
	/* The RAM-disk ESP follows the firmware in the loaded kernel region.
	 * Copy it first: the firmware destination (0x80800000) overlaps the
	 * ESP source once the firmware has been moved. x1 still points at
	 * _Payload; x2/x3/x4/x5/x6 are scratch and are reloaded below. */
	ldr		x7, _EspOffset
	add		x4, x1, x7
	movz	x5, #0x8210, lsl #16
	ldr		x6, _EspLength
_EspCopyLoop:
	ldp		x2, x3, [x4], #16
	stp		x2, x3, [x5], #16
	subs	x6, x6, #16
	b.ne		_EspCopyLoop
#endif
	mov		x4, x1
	ldr		x5, _StackBase
	cmp		x4, x5
	beq		_Entry
	ldr		x6,  _CopyLength

_CopyLoop:
	ldp		x2, x3, [x4], #16
	stp		x2, x3, [x5], #16
	subs	x6, x6, #16
	b.ne	_CopyLoop
	ldr		x5, _StackBase

_Entry:
	br		x5

_Dead:
	/* We should never get here */
	b		_Dead

_CopyLength:
	/* Only the firmware is copied; the header stays where cboot loaded it. */
	.quad UEFI_SIZE

#ifdef HAWAII_ESP_COPY
_EspOffset:
	/* Offset of the ESP from _Payload: immediately after the FD. */
	.quad UEFI_SIZE
_EspLength:
	.quad HAWAII_ESP_SIZE
#endif

.text
.align 4

_Payload:
	/* Your code will get ran right after this binary */
