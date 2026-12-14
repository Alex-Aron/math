module registered_mul_tb;
    logic clk = 0;
    logic rst = 1;
    logic i_valid = 0;
    logic [2:0] a = 0;
    logic [4:0] b = 0;
    logic o_valid;
    logic [7:0] p;
    logic pipe_valid;
    logic [7:0] pipe_product;
    logic [7:0] booth_product;

    // The default project build uses an active-low asynchronous reset.
    // For a continuous stream, connect .i_valid(1'b1).
    math_mul_registered #(
        .A_WIDTH(3),
        .B_WIDTH(5),
        .A_SIGNED(1'b1),
        .LATENCY(2),
        .KIND(math_mul_pkg::mul_kind_DADDA)
    ) dut (.clk, .rst, .i_valid, .a, .b, .o_valid, .p);

    math_mul_pipe_wallace #(
        .A_WIDTH(3),
        .B_WIDTH(5),
        .A_SIGNED(1'b1),
        .LATENCY(2)
    ) pipe (.clk, .rst, .i_valid, .a, .b, .o_valid(pipe_valid), .p(pipe_product));

    math_mul_booth4 #(.A_WIDTH(3), .B_WIDTH(5), .A_SIGNED(1'b1))
        booth (.a, .b, .p(booth_product));

    task automatic tick;
        #1 clk = 1;
        #1 clk = 0;
        if (pipe_valid !== o_valid) $fatal(1, "Pipeline valid differs from registered Dadda");
        if (pipe_valid && pipe_product !== p) $fatal(1, "Pipeline product differs from registered Dadda");
    endtask

    initial begin
        #1 rst = 0;
        tick();
        if (o_valid !== 1'b0) $fatal(1, "Reset did not clear valid");
        rst = 1;
        i_valid = 1;
        a = 3'b101;
        b = 5'd21;
        tick();
        if (o_valid !== 1'b0) $fatal(1, "Valid was early");
        if (booth_product !== 8'hc1) $fatal(1, "Booth expected -63, got %h", booth_product);
        a = 3'd3;
        b = 5'd31;
        tick();
        if (o_valid !== 1'b1 || p !== 8'hc1) $fatal(1, "Expected -63, got %h", p);
        i_valid = 0;
        tick();
        if (o_valid !== 1'b1 || p !== 8'd93) $fatal(1, "Expected 93, got %h", p);
        tick();
        if (o_valid !== 1'b0) $fatal(1, "Bubble was lost");

        i_valid = 1;
        tick();
        rst = 0;
        #1;
        if (o_valid !== 1'b0) $fatal(1, "Asynchronous reset did not clear valid");
        i_valid = 0;
        rst = 1;
        tick();
        if (o_valid !== 1'b0) $fatal(1, "Reset did not flush pending data");
        $display("SystemVerilog Dadda, pipelined Wallace, and Booth smoke passed");
        $finish;
    end
endmodule
