/*
 * moraine-gputest: does the GPU calculate correctly under load?
 *
 * Runs a compute shader over and over and compares every result with the
 * CPU's. A weak compute unit or too little voltage often shows up as wrong
 * numbers long before anything crashes or the kernel logs a word. Buffers
 * are freed and allocated again between passes, so results that come from
 * stale address translations are caught too.
 *
 *   moraine-gputest [-t SECONDS] [-q]
 *
 * Exit status: 0 all correct, 1 wrong results, 2 could not run,
 *              3 the GPU stopped answering
 *
 * SPDX-License-Identifier: MIT
 */
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <vulkan/vulkan.h>
#include "gputest.spv.h"

#define ITEMS  (1u << 22)            /* results per pass */
#define TABLE  (1u << 24)            /* table entries, 64 MiB */
#define GROUP  256u
#define ITERS  4096u

static VkInstance inst;
static VkPhysicalDevice phys;
static VkDevice dev;
static VkQueue queue;
static VkPhysicalDeviceMemoryProperties mem;

struct buf { VkBuffer b; VkDeviceMemory m; void *p; VkDeviceSize size; };

static void die(int code, const char *what, VkResult r)
{
	fprintf(stderr, "moraine-gputest: %s (%d)\n", what, r);
	exit(code);
}

/* A lost device or a fence that never comes: the GPU hung. */
static void check(VkResult r, const char *what)
{
	if (r == VK_SUCCESS)
		return;
	if (r == VK_ERROR_DEVICE_LOST || r == VK_TIMEOUT) {
		printf("result: the GPU stopped answering (%s)\n", what);
		fflush(stdout);
		_exit(3);
	}
	die(2, what, r);
}

static struct buf alloc_buf(VkDeviceSize size)
{
	struct buf b = { .size = size };
	VkMemoryRequirements req;
	const VkMemoryPropertyFlags need = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
	int type = -1;

	check(vkCreateBuffer(dev, &(VkBufferCreateInfo){
		.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, .size = size,
		.usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT }, NULL, &b.b), "buffer");
	vkGetBufferMemoryRequirements(dev, b.b, &req);
	/* cached memory if there is any: the CPU reads every result back */
	for (int pass = 0; pass < 2 && type < 0; pass++)
		for (uint32_t i = 0; i < mem.memoryTypeCount && type < 0; i++) {
			VkMemoryPropertyFlags want = need | (pass ? 0 : VK_MEMORY_PROPERTY_HOST_CACHED_BIT);
			if ((req.memoryTypeBits >> i & 1) && (mem.memoryTypes[i].propertyFlags & want) == want)
				type = i;
		}
	if (type < 0)
		die(2, "no usable memory type", 0);
	check(vkAllocateMemory(dev, &(VkMemoryAllocateInfo){
		.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
		.allocationSize = req.size, .memoryTypeIndex = type }, NULL, &b.m), "memory (is a model loaded?)");
	check(vkBindBufferMemory(dev, b.b, b.m, 0), "bind");
	check(vkMapMemory(dev, b.m, 0, VK_WHOLE_SIZE, 0, &b.p), "map");
	return b;
}

static void free_buf(struct buf *b)
{
	vkDestroyBuffer(dev, b->b, NULL);
	vkFreeMemory(dev, b->m, NULL);
}

/* The right answers, the same steps as gputest.comp. Needs -ffp-contract=off:
 * the multiplication and the addition round separately in the shader too. */
static uint32_t *table, *want_int, *want_flt;
static uint32_t next_group;

static void *expect(void *arg)
{
	uint32_t g, x[GROUP], y[GROUP], lds[GROUP];
	float f[GROUP];

	(void)arg;
	while ((g = __atomic_fetch_add(&next_group, 1, __ATOMIC_RELAXED)) < ITEMS / GROUP) {
		uint32_t base = g * GROUP;

		for (uint32_t l = 0; l < GROUP; l++) {
			uint32_t i = base + l;
			x[l] = i * 2654435761u + 12345u;
			y[l] = i ^ 0x5bd1e995u;
			f[l] = 1.0f + (float)(i & 4095u) * (1.0f / 4096.0f);
		}
		for (uint32_t j = 0; j < ITERS; j++) {
			for (uint32_t l = 0; l < GROUP; l++) {
				x[l] = x[l] * 1664525u + 1013904223u + j;
				y[l] = (y[l] << 7 | y[l] >> 25) + (x[l] ^ x[l] >> 15);
				f[l] = f[l] * 0.99951171875f + (float)(y[l] & 1023u) * (1.0f / 1048576.0f);
			}
			if ((j & 15u) == 0)
				for (uint32_t l = 0; l < GROUP; l++)
					x[l] ^= table[y[l] & (TABLE - 1)];
		}
		for (uint32_t l = 0; l < GROUP; l++)
			lds[l] = x[l] ^ y[l];
		for (uint32_t l = 0; l < GROUP; l++) {
			uint32_t a = x[l] + lds[(l * 17u + 5u) & 255u], b = y[l] ^ lds[l ^ 255u];
			want_int[base + l] = a ^ b;
			memcpy(&want_flt[base + l], &f[l], 4);
		}
	}
	return NULL;
}

static double now(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec + t.tv_nsec / 1e9;
}

int main(int argc, char **argv)
{
	int c, quiet = 0, seconds = 120;
	uint32_t n = 0, qf = 0;

	while ((c = getopt(argc, argv, "t:q")) != -1) {
		if (c == 't') seconds = atoi(optarg);
		else if (c == 'q') quiet = 1;
		else { fprintf(stderr, "usage: moraine-gputest [-t SECONDS] [-q]\n"); return 64; }
	}
	if (seconds < 1) seconds = 1;

	VkResult r = vkCreateInstance(&(VkInstanceCreateInfo){
		.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,
		.pApplicationInfo = &(VkApplicationInfo){ .sType = VK_STRUCTURE_TYPE_APPLICATION_INFO,
			.pApplicationName = "moraine-gputest", .apiVersion = VK_API_VERSION_1_1 } }, NULL, &inst);
	if (r) die(2, "no Vulkan", r);
	n = 1;
	r = vkEnumeratePhysicalDevices(inst, &n, &phys);
	if ((r && r != VK_INCOMPLETE) || !n) die(2, "no Vulkan GPU", r);

	VkPhysicalDeviceProperties prop;
	VkQueueFamilyProperties fam[16];
	vkGetPhysicalDeviceProperties(phys, &prop);
	vkGetPhysicalDeviceMemoryProperties(phys, &mem);
	n = 16;
	vkGetPhysicalDeviceQueueFamilyProperties(phys, &n, fam);
	while (qf < n && !(fam[qf].queueFlags & VK_QUEUE_COMPUTE_BIT)) qf++;
	if (qf == n) die(2, "no compute queue", 0);
	printf("GPU: %s\n", prop.deviceName);

	check(vkCreateDevice(phys, &(VkDeviceCreateInfo){
		.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, .queueCreateInfoCount = 1,
		.pQueueCreateInfos = &(VkDeviceQueueCreateInfo){ .sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,
			.queueFamilyIndex = qf, .queueCount = 1, .pQueuePriorities = &(float){ 1 } } }, NULL, &dev), "device");
	vkGetDeviceQueue(dev, qf, 0, &queue);

	/* what to expect, once */
	table = malloc(TABLE * 4ul);
	want_int = malloc(ITEMS * 4ul);
	want_flt = malloc(ITEMS * 4ul);
	if (!table || !want_int || !want_flt) die(2, "not enough memory", 0);
	for (uint32_t i = 0, s = 1; i < TABLE; i++) {
		s ^= s << 13; s ^= s >> 17; s ^= s << 5;
		table[i] = s;
	}
	printf("working out the right answers on the CPU ...\n");
	fflush(stdout);
	pthread_t th[64];
	int nth = sysconf(_SC_NPROCESSORS_ONLN);
	if (nth > 64) nth = 64;
	for (int i = 0; i < nth; i++)
		if (pthread_create(&th[i], NULL, expect, NULL)) { nth = i; break; }
	if (!nth) expect(NULL);
	for (int i = 0; i < nth; i++) pthread_join(th[i], NULL);

	/* pipeline */
	VkShaderModule sm; VkDescriptorSetLayout dsl; VkPipelineLayout pl; VkPipeline pipe;
	VkDescriptorPool dp; VkDescriptorSet ds; VkCommandPool cp; VkCommandBuffer cb; VkFence fence;
	VkDescriptorSetLayoutBinding bind[3];
	for (uint32_t i = 0; i < 3; i++)
		bind[i] = (VkDescriptorSetLayoutBinding){ i, VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 1, VK_SHADER_STAGE_COMPUTE_BIT, NULL };
	check(vkCreateShaderModule(dev, &(VkShaderModuleCreateInfo){ .sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
		.codeSize = sizeof(gputest_spv), .pCode = gputest_spv }, NULL, &sm), "shader");
	check(vkCreateDescriptorSetLayout(dev, &(VkDescriptorSetLayoutCreateInfo){
		.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO, .bindingCount = 3, .pBindings = bind }, NULL, &dsl), "layout");
	check(vkCreatePipelineLayout(dev, &(VkPipelineLayoutCreateInfo){
		.sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO, .setLayoutCount = 1, .pSetLayouts = &dsl,
		.pushConstantRangeCount = 1, .pPushConstantRanges = &(VkPushConstantRange){ VK_SHADER_STAGE_COMPUTE_BIT, 0, 8 } }, NULL, &pl), "layout");
	check(vkCreateComputePipelines(dev, NULL, 1, &(VkComputePipelineCreateInfo){
		.sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO, .layout = pl,
		.stage = { .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
			.stage = VK_SHADER_STAGE_COMPUTE_BIT, .module = sm, .pName = "main" } }, NULL, &pipe), "pipeline");
	check(vkCreateDescriptorPool(dev, &(VkDescriptorPoolCreateInfo){
		.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO, .maxSets = 1, .poolSizeCount = 1,
		.pPoolSizes = &(VkDescriptorPoolSize){ VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, 3 } }, NULL, &dp), "pool");
	check(vkAllocateDescriptorSets(dev, &(VkDescriptorSetAllocateInfo){
		.sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO, .descriptorPool = dp,
		.descriptorSetCount = 1, .pSetLayouts = &dsl }, &ds), "set");
	check(vkCreateCommandPool(dev, &(VkCommandPoolCreateInfo){ .sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,
		.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT, .queueFamilyIndex = qf }, NULL, &cp), "pool");
	check(vkAllocateCommandBuffers(dev, &(VkCommandBufferAllocateInfo){
		.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, .commandPool = cp,
		.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY, .commandBufferCount = 1 }, &cb), "commands");
	check(vkCreateFence(dev, &(VkFenceCreateInfo){ .sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO }, NULL, &fence), "fence");

	unsigned long passes = 0, bad_int = 0, bad_flt = 0, bad_pass = 0;
	double t0 = now(), told = t0;
	struct buf tb = { 0 }, hole = { 0 };

	do {
		/*
		 * Fresh buffers each pass. The table moves every fourth pass, and a
		 * block of changing size is held meanwhile, so that addresses get
		 * reused for different memory.
		 */
		if (passes % 4 == 0) {
			if (tb.b) free_buf(&tb);
			if (hole.b) free_buf(&hole);
			hole = alloc_buf((1 + passes / 4 % 7) * 1048576ul);
			tb = alloc_buf(TABLE * 4ul);
			memcpy(tb.p, table, TABLE * 4ul);
		}
		struct buf a = alloc_buf(ITEMS * 4ul), f = alloc_buf(ITEMS * 4ul);
		memset(a.p, 0xa5, ITEMS * 4ul);
		memset(f.p, 0xa5, ITEMS * 4ul);

		VkDescriptorBufferInfo bi[3] = { { tb.b, 0, VK_WHOLE_SIZE }, { a.b, 0, VK_WHOLE_SIZE }, { f.b, 0, VK_WHOLE_SIZE } };
		VkWriteDescriptorSet w = { .sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET, .dstSet = ds,
			.descriptorCount = 3, .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, .pBufferInfo = bi };
		/* consecutive bindings: one write fills all three */
		vkUpdateDescriptorSets(dev, 1, &w, 0, NULL);

		check(vkBeginCommandBuffer(cb, &(VkCommandBufferBeginInfo){ .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO }), "commands");
		vkCmdBindPipeline(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pipe);
		vkCmdBindDescriptorSets(cb, VK_PIPELINE_BIND_POINT_COMPUTE, pl, 0, 1, &ds, 0, NULL);
		vkCmdPushConstants(cb, pl, VK_SHADER_STAGE_COMPUTE_BIT, 0, 8, (uint32_t[2]){ TABLE - 1, ITERS });
		vkCmdDispatch(cb, ITEMS / GROUP, 1, 1);
		vkCmdPipelineBarrier(cb, VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT, VK_PIPELINE_STAGE_HOST_BIT, 0, 1,
			&(VkMemoryBarrier){ .sType = VK_STRUCTURE_TYPE_MEMORY_BARRIER,
				.srcAccessMask = VK_ACCESS_SHADER_WRITE_BIT, .dstAccessMask = VK_ACCESS_HOST_READ_BIT }, 0, NULL, 0, NULL);
		check(vkEndCommandBuffer(cb), "commands");
		check(vkQueueSubmit(queue, 1, &(VkSubmitInfo){ .sType = VK_STRUCTURE_TYPE_SUBMIT_INFO,
			.commandBufferCount = 1, .pCommandBuffers = &cb }, fence), "submit");
		check(vkWaitForFences(dev, 1, &fence, VK_TRUE, 60000000000ull), "waiting for a pass");
		check(vkResetFences(dev, 1, &fence), "fence");

		if (memcmp(a.p, want_int, ITEMS * 4ul) || memcmp(f.p, want_flt, ITEMS * 4ul)) {
			unsigned long bi0 = bad_int, bf0 = bad_flt;
			for (uint32_t i = 0; i < ITEMS; i++) {
				bad_int += ((uint32_t *)a.p)[i] != want_int[i];
				bad_flt += ((uint32_t *)f.p)[i] != want_flt[i];
			}
			if (bad_pass++ < 5)
				printf("pass %lu: %lu integer and %lu float results wrong, of %u\n",
				       passes + 1, bad_int - bi0, bad_flt - bf0, ITEMS);
		}
		free_buf(&a);
		free_buf(&f);
		passes++;
		if (!quiet && now() - told >= 10) {
			told = now();
			printf("%3.0f s: %lu passes, %lu with wrong results\n", told - t0, passes, bad_pass);
			fflush(stdout);
		}
	} while (now() - t0 < seconds);

	if (bad_pass)
		printf("result: %lu of %lu passes wrong (%lu integer, %lu float values)\n", bad_pass, passes, bad_int, bad_flt);
	else
		printf("result: all %lu passes correct in %.0f s\n", passes, now() - t0);
	return bad_pass ? 1 : 0;
}
